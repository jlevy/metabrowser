"""What asks for a list, and what a job decides, while the repository's catalog is in use.

An answer about a list waits once for a catalog in use, however many reads it makes, and
says the catalog is in use before its page gives up (:mod:`.catalog_wait`). These hold
the routes to that, and most jobs that ask GitHub for what is due to a wait of their own,
after which they decide on what is saved and not on what their askers could not read.
``tests/test_github_provider_seed.py`` holds each read of a list to it, for this build's
store and for an earlier version's, and ``cli-github-pulls-in-use.txt`` shows what
``metab`` prints of the routes.
"""

from __future__ import annotations

import asyncio
import re
import threading
import time
from collections.abc import Callable, Coroutine, Generator
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

import metabrowser
from metabrowser.builtin_plugins.github import (
    activity,
    catalog_wait,
    contributors,
    gh,
    gh_budget,
    issue_list_route,
    pull_catalog,
    pull_commits,
    pull_commits_route,
    pull_files_route,
    pull_labels,
    pull_list,
    pull_list_route,
    pull_stacks,
    pull_status_scan,
    releases,
    repo_metadata,
    sidekick,
)
from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from metabrowser.builtin_plugins.github.served_pull import PROBE_WAIT_S
from metabrowser.cache import local_sqlite
from metabrowser.cache.paths import source_pulls_catalog, source_pulls_directory
from metabrowser.mirror_refresh import RefreshCoordinator, lifespan_refresh
from tests.github_pull_fixture import FETCHED_AT, READER
from tests.provider_store_support import (
    built_apart,
    leases_released,  # noqa: F401  # pyright: ignore[reportUnusedImport]
    owned_by_another_process,
)
from tests.test_github_provider_seed import (  # pyright: ignore[reportPrivateUsage]
    _ONE_MORE_ROW,
    SLUG,
    _another_thread_at,
    _AnotherThread,
    _filled,
    _repository,
)

# Every test here opens more than one cache home.
pytestmark = pytest.mark.usefixtures("leases_released")

PULLS, PULLS_REFRESH = "/pulls", "/pulls-refresh"
ISSUES, ISSUES_REFRESH = "/issues", "/issues-refresh"
# Each list's refresh: its route, its module, and what that module reads the window with.
_LISTS: dict[str, tuple[str, ModuleType, str]] = {
    "pull requests": (PULLS_REFRESH, pull_list_route, "read_catalog_window"),
    "issues": (ISSUES_REFRESH, issue_list_route, "read_issue_catalog_window"),
}


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    """A repository whose list this process has saved nothing of and has yet to write."""

    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    repository = _repository(tmp_path / "home")
    built_apart(repository, source_pulls_directory(SLUG), _filled([1, 2]))
    monkeypatch.setattr(pull_list_route, "served_repository", lambda _app: repository)
    # What each list's job was asked for, which a job takes away as it ends. No job runs
    # here, so nothing of it may be left for the next test.
    for module in (pull_list_route, issue_list_route):
        monkeypatch.setattr(module, "_DEMANDS", {})
    return repository


@pytest.fixture
def routes() -> Generator[TestClient]:
    """The lists' own handlers, without the core that shows a plugin's ``503`` as its own answer."""

    app = Starlette(
        routes=[
            Route(PULLS, sidekick.pulls_handler),
            Route(ISSUES, sidekick.issues_handler),
            Route(PULLS_REFRESH, sidekick.pulls_refresh_handler, methods=["POST"]),
            Route(ISSUES_REFRESH, sidekick.issues_refresh_handler, methods=["POST"]),
        ],
        lifespan=lifespan_refresh,
    )
    with TestClient(app) as client:
        yield client


def _jobs(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Every job a route starts from here on, by the coordinator's key; none of them runs."""

    started: list[object] = []

    def start(_self: RefreshCoordinator, key: object, *_args: object, **_kwargs: object) -> str:
        started.append(key)
        return "started"

    monkeypatch.setattr(RefreshCoordinator, "start", start)
    return started


def _says_in_use(answer: Any) -> None:
    assert answer.status_code == 503
    assert answer.json() == {"error": sidekick.CATALOG_BUSY_TEXT, "code": "cache_busy"}
    assert answer.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "ask",
    [
        lambda routes: routes.get(PULLS),
        lambda routes: routes.get(ISSUES),
        lambda routes: routes.post(PULLS_REFRESH, json={}),
        lambda routes: routes.post(PULLS_REFRESH, json={"retry": True}),
        lambda routes: routes.post(ISSUES_REFRESH, json={}),
        lambda routes: routes.post(ISSUES_REFRESH, json={"retry": True}),
    ],
    ids=["pulls", "issues", "pulls ask", "pulls Retry", "issues ask", "issues Retry"],
)
def test_a_list_in_use_is_a_503_that_names_its_cause_and_starts_nothing(
    repository: ListedRepository,
    routes: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    ask: Callable[[TestClient], Any],
) -> None:
    """The answer is no list, says by its code that the saved data is in use, and can be repeated.

    Core turns the status into its own ``plugin_error``, which carries the sentence and
    not the code, so only here is the answer seen as the plugin gives it.
    """

    started = _jobs(monkeypatch)
    monkeypatch.setattr(catalog_wait, "ANSWER_WAIT_S", 0.05)
    with _another_thread_at(repository, source_pulls_catalog(SLUG)):
        _says_in_use(ask(routes))
    assert started == []
    assert ask(routes).status_code in (200, 202)


@pytest.mark.parametrize(
    "ask",
    [
        lambda routes: routes.get(PULLS),
        lambda routes: routes.get(ISSUES),
        lambda routes: routes.post(PULLS_REFRESH, json={"retry": True}),
        lambda routes: routes.post(ISSUES_REFRESH, json={"retry": True}),
    ],
    ids=["pulls", "issues", "pulls Retry", "issues Retry"],
)
def test_a_list_another_process_keeps_from_being_read_is_in_use_when_its_wait_ends(
    repository: ListedRepository,
    routes: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    ask: Callable[[TestClient], Any],
) -> None:
    """SQLite's own wait for another process's lock is part of the answer's wait.

    The catalog's owner holds the lock that every read of another process takes first.
    A read waits for it until the answer's wait ends, and no longer, so the page hears
    that the data is in use before it gives up. A connection that waited SQLite's own
    busy timeout whatever was left would answer five seconds after each try began.
    """

    started = _jobs(monkeypatch)
    monkeypatch.setattr(catalog_wait, "ANSWER_WAIT_S", 1.0)
    catalog = repository.home / source_pulls_catalog(SLUG)
    with owned_by_another_process(catalog, [_ONE_MORE_ROW], reads_held_off=True):
        asked = time.monotonic()
        answer = ask(routes)
        took = time.monotonic() - asked
    _says_in_use(answer)
    assert started == []
    # It waited for the owner to let go, and the margin is for a loaded machine.
    assert catalog_wait.ANSWER_WAIT_S / 2 < took < catalog_wait.ANSWER_WAIT_S + 2.5


@pytest.mark.parametrize("of", _LISTS)
def test_a_refresh_starts_nothing_when_the_list_it_answers_with_is_in_use(
    repository: ListedRepository, routes: TestClient, monkeypatch: pytest.MonkeyPatch, of: str
) -> None:
    """Due by what was read first, it still starts no job once the list cannot be read.

    A refresh reads twice before it starts one: what is due, and the list as it was. The
    catalog can come into use in between, and a job started then would find it in use.
    """

    route, module, window = _LISTS[of]
    started = _jobs(monkeypatch)

    def in_use(*_args: object) -> object:
        raise catalog_wait.CatalogBusyError

    with monkeypatch.context() as now:
        now.setattr(module, window, in_use)
        _says_in_use(routes.post(route, json={"retry": True}))
    assert started == []
    assert routes.post(route, json={"retry": True}).status_code == 202
    assert started != []


@pytest.mark.parametrize("of", _LISTS)
def test_a_list_in_use_after_the_start_is_answered_as_it_was_read_before(
    repository: ListedRepository, routes: TestClient, monkeypatch: pytest.MonkeyPatch, of: str
) -> None:
    """The last read only brings the answer up to date, so a job that was started is told of.

    With no job running by then, as here, a refresh reads the list once more to show how
    one that ended had left it.
    """

    route, module, window = _LISTS[of]
    _jobs(monkeypatch)
    read = getattr(module, window)
    reads: list[object] = []

    def then_in_use(*args: Any) -> object:
        reads.append(args)
        if len(reads) > 1:
            raise catalog_wait.CatalogBusyError
        return read(*args)

    monkeypatch.setattr(module, window, then_in_use)
    answer = routes.post(route, json={"retry": True})
    assert len(reads) == 2
    assert (answer.status_code, answer.json()["refresh"]) == (202, "started")


@pytest.mark.parametrize("of", _LISTS)
def test_every_read_of_the_list_for_one_refresh_waits_until_one_time(
    repository: ListedRepository, routes: TestClient, monkeypatch: pytest.MonkeyPatch, of: str
) -> None:
    """What is due, what the list holds, when its statuses were last read: one wait for all."""

    route, _module, _window = _LISTS[of]
    _jobs(monkeypatch)
    pool = local_sqlite.LocalSqlitePool
    read = pool.read_connection
    ends: list[float | None] = []

    def reading(*args: Any, **kwargs: Any) -> Any:
        ends.append(kwargs["turn_until"])
        return read(*args, **kwargs)

    monkeypatch.setattr(pool, "read_connection", reading)
    assert routes.post(route, json={"retry": True}).status_code == 202
    assert len(ends) > 1
    assert len(set(ends)) == 1 and None not in ends


@pytest.mark.parametrize("of", _LISTS)
def test_a_job_a_refresh_starts_is_not_in_its_askers_wait(
    repository: ListedRepository, routes: TestClient, monkeypatch: pytest.MonkeyPatch, of: str
) -> None:
    """A job goes on after the answer that started it, so its reads do not end with that one's.

    A task copies the context it is begun in, and one begun inside the answer's wait
    would give up on every read of the catalog once the answer's time was over.
    """

    route, _module, _window = _LISTS[of]
    seen: list[float | None] = []

    def start(_self: RefreshCoordinator, *_args: object, **_kwargs: object) -> str:
        seen.append(catalog_wait.ends_at())
        return "started"

    monkeypatch.setattr(RefreshCoordinator, "start", start)
    assert routes.post(route, json={"retry": True}).status_code == 202
    assert seen and set(seen) == {None}


def test_a_wait_that_is_over_reads_what_is_free_and_waits_for_nothing(
    repository: ListedRepository,
) -> None:
    """What need not be waited for is read whatever the time, and nothing else is.

    So an answer that spent its time on one read still makes the others it can, and a
    caller that may not wait at all asks for what can be read at once.
    """

    def listed() -> pull_catalog.CatalogState | None:
        return pull_catalog.read_catalog(repository.home, repository.slug)

    with catalog_wait.one_wait(time.monotonic() - 1):
        assert listed() is not None
        with _another_thread_at(repository, source_pulls_catalog(SLUG)):
            asked = time.monotonic()
            with pytest.raises(catalog_wait.CatalogBusyError):
                listed()
            # A read made alone waits five seconds for its turn.
            assert time.monotonic() - asked < 1


def test_no_scan_of_the_statuses_starts_while_when_the_last_one_ran_cannot_be_read(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A scan reads every open pull request's status, so one is not started on a guess.

    The list's ask starts it after the list is read, and the catalog can come into use in
    between. The ask's answer stands, and the next ask starts the scan that is due.
    """

    started = _jobs(monkeypatch)
    monkeypatch.setattr(catalog_wait, "ANSWER_WAIT_S", 0.05)

    async def ask() -> tuple[str, str | None]:
        coordinator = RefreshCoordinator()
        scan = await pull_status_scan.ask_status_scan(
            repository, coordinator, reader=f"gh:{READER}", git_dir=None
        )
        return scan, await pull_status_scan.scan_ended_at(repository, coordinator)

    with _another_thread_at(repository, source_pulls_catalog(SLUG)):
        assert asyncio.run(ask()) == ("not_due", None)
    assert started == []
    assert asyncio.run(ask()) == ("started", None)
    assert len(started) == 1


# ── What a job decides ────────────────────────────────────────────────────────


type _Job = Callable[[ListedRepository, RefreshCoordinator], object]
PULL = 7


def _of_the_repository(
    refresh: Callable[[ListedRepository], Coroutine[Any, Any, None]],
) -> _Job:
    return lambda repository, coordinator: coordinator.start(
        "job", partial(refresh, repository), network=False
    )


# The jobs that decide again on what the catalog says is due, as their routes start them.
# Those of the two lists are in tests/test_github_provider_seed.py. A job for one pull
# request's record or one issue's does not decide again.
_JOBS: dict[str, _Job] = {
    "repository metadata": _of_the_repository(repo_metadata.refresh_repo_metadata),
    "activity": _of_the_repository(activity.refresh_repo_activity),
    "releases": _of_the_repository(releases.refresh_repo_releases),
    "stacks": _of_the_repository(pull_stacks.refresh_stacks),
    "labels": _of_the_repository(pull_labels.refresh_labels),
    "contributors": _of_the_repository(
        partial(contributors.refresh_contributors, sample_oids=("a" * 40,))
    ),
    "contributors, on a reader's Retry": _of_the_repository(
        partial(contributors.refresh_contributors, sample_oids=("a" * 40,), retry=True)
    ),
    "a pull request's files": lambda repository, coordinator: pull_files_route.start_files_refresh(
        pull_files_route.FilesView(PULL, repository, coordinator, False, None),
        pull_files_route.FilesRefreshRequest(PULL, False),
        wanted=True,
        local=None,
    ),
    "a pull request's commits": lambda repository, coordinator: (
        pull_commits_route.start_commits_refresh(
            pull_commits_route.PullCommitsView(PULL, repository, coordinator, False, None),
            pull_commits_route.CommitsRefreshRequest(PULL),
            wanted=True,
        )
    ),
}


def _limited(repository: ListedRepository) -> None:
    """GitHub's limit, met by the build that kept this store, and known from it alone."""

    stamp = PullRefreshStamp(
        outcome="rate_limited", at=utc_stamp(FETCHED_AT), reset_at="2099-01-01T00:00:00Z"
    )
    home, slug = repository.home, repository.slug
    pull_list.write_list_refresh(home, slug, "all", stamp)
    pull_list.write_files_refresh(home, slug, PULL, stamp)
    pull_commits.write_commits_refresh(home, slug, PULL, stamp)
    gh_budget.forget()


def _github(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """What GitHub is asked from here on; it does not answer."""

    asked: list[object] = []

    async def run(args: object, **_kwargs: object) -> Any:
        asked.append(args)
        raise gh.GhError("GitHub did not answer", state="network_error", cause="no_answer")

    monkeypatch.setattr(gh, "_run", run)
    return asked


async def _run(
    job: _Job,
    repository: ListedRepository,
    *,
    after_s: float = 0,
    then: Callable[[], None] = lambda: None,
) -> None:
    """Run *job* to its end, and *then* once it has ended or *after_s* seconds are over."""

    coordinator = RefreshCoordinator()
    try:
        job(repository, coordinator)
        await coordinator.drain(timeout_s=after_s)
    finally:
        then()  # before the close, which waits for the job and all that holds it up
    await coordinator.drain(timeout_s=20)
    await coordinator.aclose()


@pytest.mark.parametrize("limited", [True, False], ids=["a limit is saved", "nothing is saved"])
@pytest.mark.parametrize("of", _JOBS)
def test_a_job_decides_on_what_is_saved_and_not_on_what_its_ask_could_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, of: str, limited: bool
) -> None:
    """A limit GitHub set holds a job whose ask found the catalog in use.

    To that ask nothing was saved, so it was due and started the job. The job waits for
    the catalog, and asks GitHub only for what the catalog then says is due.
    """

    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    repository = _repository(tmp_path / "home")
    built_apart(
        repository,
        source_pulls_directory(SLUG),
        _filled([1, 2], then=_limited if limited else None),
    )
    asked = _github(monkeypatch)
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.01)
    another = _AnotherThread(repository, source_pulls_catalog(SLUG))
    early: list[object] = []

    def leave() -> None:
        early.extend(asked)
        another.leave()

    another.come()
    asyncio.run(_run(_JOBS[of], repository, after_s=0.2, then=leave))
    assert early == []
    assert (asked == []) is limited, asked


@pytest.mark.parametrize("of", _JOBS)
def test_a_job_that_cannot_read_what_is_saved_ends_as_if_never_asked(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, of: str
) -> None:
    """In use for as long as a write waits, the catalog says nothing, and so does the job.

    A failure it kept, on the disk or in this process, would hold the next ask back for
    minutes, though nothing failed but one read.
    """

    asked = _github(monkeypatch)
    another = _AnotherThread(repository, source_pulls_catalog(SLUG))
    with monkeypatch.context() as now:
        now.setattr(catalog_wait, "DIR_LOCK_TIMEOUT_S", 0.05)
        now.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.01)
        another.come()
        asyncio.run(_run(_JOBS[of], repository, after_s=5, then=another.leave))
    assert asked == []
    asyncio.run(_run(_JOBS[of], repository))
    assert asked != []


def test_a_job_waits_by_itself_and_leaves_when_it_is_cancelled(
    repository: ListedRepository,
) -> None:
    """Its wait is not one it was begun in, and is over when the job has been cancelled."""

    left = threading.Event()

    def listed() -> None:
        try:
            pull_catalog.read_catalog(repository.home, repository.slug)
        finally:
            left.set()

    async def cancelled() -> None:
        with catalog_wait.one_wait(time.monotonic() - 1):
            waiting = asyncio.create_task(catalog_wait.as_a_write(listed))
        await asyncio.sleep(0.2)
        assert not waiting.done()
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        assert left.is_set()

    with _another_thread_at(repository, source_pulls_catalog(SLUG)):
        asyncio.run(cancelled())


_PAGE = Path(metabrowser.__file__).parent / "builtin_plugins/github/operational-requests.js"
_DEADLINE = re.compile(
    r"^export const VISIBLE_METADATA_TIMEOUT_MS = ([0-9][0-9_]*);$", re.MULTILINE
)


def test_the_page_outwaits_an_answer_whose_list_is_in_use() -> None:
    """The answer that the saved data is in use reaches the page that asked.

    A page that gave up first would report a list it could not reach. Beside the catalog,
    an answer waits for one thing at most, a refresh's probe of the list. The numbers are
    written in two languages, so nothing but this holds them together.
    """

    found: list[str] = _DEADLINE.findall(_PAGE.read_text(encoding="utf-8"))
    assert len(found) == 1, f"the page's deadline is no longer one whole number in {_PAGE.name}"
    assert int(found[0].replace("_", "")) >= (catalog_wait.ANSWER_WAIT_S + PROBE_WAIT_S) * 1000
