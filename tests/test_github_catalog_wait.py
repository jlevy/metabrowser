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
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Coroutine, Generator
from datetime import timedelta
from functools import partial
from pathlib import Path
from types import ModuleType, SimpleNamespace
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
    pull_list_probe,
    pull_list_route,
    pull_prefetch,
    pull_route,
    pull_stacks,
    pull_status_scan,
    pull_timeline,
    pulls,
    releases,
    repo_metadata,
    sidekick,
)
from metabrowser.builtin_plugins.github.contributors import (
    CommitAttributionWrite,
    hash_email,
    publish_contributors,
)
from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    PULL_RECORD_SCHEMA,
    PullRecord,
    PullRefreshStamp,
    PullRequest,
    PullSide,
    Truncation,
    write_pull_record,
)
from metabrowser.builtin_plugins.github.pull_stacks import (
    NativeStack,
    StackPage,
    StackSnapshot,
    publish_stacks,
)
from metabrowser.builtin_plugins.github.pull_status import (
    BUCKETS,
    ChecksSummary,
    PullChecks,
    PullStatus,
)
from metabrowser.builtin_plugins.github.pull_status_store import write_pull_checks
from metabrowser.builtin_plugins.github.served_pull import PROBE_WAIT_S, ServedPulls
from metabrowser.cache import local_sqlite
from metabrowser.cache.paths import source_pulls_catalog, source_pulls_directory
from metabrowser.config_file import ResolvedContributorAliases
from metabrowser.mirror_refresh import RefreshCoordinator, lifespan_refresh
from metabrowser.plugin_loader.discovery import LoadedPlugin, _try_load_plugin
from metabrowser.plugin_loader.static_assets import _make_data_hook_handler
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    generated_item,
    make_v8_catalog,
    seed_catalog,
)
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
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    pull_timeline.forget()
    repository = _repository(tmp_path / "home")
    built_apart(
        repository,
        source_pulls_directory(SLUG),
        _filled([1, 2], then=_with_timeline_record),
    )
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


def test_a_list_whose_catalog_could_not_be_upgraded_in_time_is_in_use_and_not_empty(
    repository: ListedRepository, routes: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The one write an answer makes, to bring an earlier schema's catalog to this build's.

    The rows are read once that is done. Here another thread comes to the catalog after
    the look that finds it earlier and before that write, which then waits for the
    thread. It waits no longer than the answer's reads do, and says what they say then:
    an answer with no list would have GitHub asked for one that is saved.
    """

    make_v8_catalog(repository)
    another = _AnotherThread(repository, source_pulls_catalog(SLUG))
    pool = local_sqlite.LocalSqlitePool
    write = pool.write_transaction

    def once_another_came(*args: Any, **kwargs: Any) -> Any:
        another.come()
        return write(*args, **kwargs)

    with monkeypatch.context() as now:
        now.setattr(catalog_wait, "ANSWER_WAIT_S", 0.5)
        now.setattr(pool, "write_transaction", once_another_came)
        asked = time.monotonic()
        try:
            answer = routes.get(f"{PULLS}?author=contributor")
            # A write made alone waits ten seconds for the pool (SLOT_WAIT_S).
            assert time.monotonic() - asked < 5
        finally:
            another.leave()
    _says_in_use(answer)
    assert [row["number"] for row in routes.get(f"{PULLS}?author=contributor").json()["rows"]] == [
        2,
        1,
    ]


_HOLDS_WRITE_LOCK = """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1], isolation_level=None)
db.execute("BEGIN IMMEDIATE")
print("ready", flush=True)
sys.stdin.readline()
db.execute("ROLLBACK")
db.close()
"""


@pytest.mark.parametrize("how", ["write lock from the start", "owner arrives at upgrade write"])
def test_a_list_whose_upgrade_meets_another_processs_lock_is_in_use_and_not_empty(
    repository: ListedRepository,
    routes: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    how: str,
) -> None:
    """An upgrade blocked by another process's SQLite lock respects ANSWER_WAIT_S and returns 503.

    Without bounding SQLite's busy timeout and translating external SQLITE_BUSY to
    CatalogBusyError, a filtered read on a v8 catalog waits past ANSWER_WAIT_S and
    returns empty ("nothing saved") instead of 503 cache_busy.
    """

    make_v8_catalog(repository)
    catalog = repository.home / source_pulls_catalog(SLUG)
    monkeypatch.setattr(catalog_wait, "ANSWER_WAIT_S", 0.5)

    if how == "write lock from the start":
        holder = subprocess.Popen(
            [sys.executable, "-c", _HOLDS_WRITE_LOCK, str(catalog)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            assert holder.stdout is not None and holder.stdin is not None
            assert holder.stdout.readline().strip() == "ready", holder.communicate(timeout=10)
            asked = time.monotonic()
            answer = routes.get(f"{PULLS}?author=contributor")
            took = time.monotonic() - asked
        finally:
            holder.communicate("\n", timeout=10)
        expected_all = [2, 1]
    else:
        pool = local_sqlite.LocalSqlitePool
        write = pool.write_transaction

        def while_another_owns(*args: Any, **kwargs: Any) -> Any:
            with owned_by_another_process(catalog, [_ONE_MORE_ROW], reads_held_off=True):
                return write(*args, **kwargs)

        with monkeypatch.context() as now:
            now.setattr(pool, "write_transaction", while_another_owns)
            asked = time.monotonic()
            answer = routes.get(f"{PULLS}?author=contributor")
            took = time.monotonic() - asked
        expected_all = [99, 2, 1]

    _says_in_use(answer)
    assert took < 3.0
    assert [row["number"] for row in routes.get(f"{PULLS}?author=contributor").json()["rows"]] == [
        2,
        1,
    ]
    assert [row["number"] for row in routes.get(PULLS).json()["rows"]] == expected_all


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


def _sample_record(number: int) -> PullRecord:
    stamp = utc_stamp(FETCHED_AT)
    return PullRecord(
        schema_version=PULL_RECORD_SCHEMA,
        source=CANONICAL,
        number=number,
        fetched_at=stamp,
        reader=f"gh:{READER}",
        etags={},
        pull=PullRequest(
            number=number,
            title=f"Sample pull {number}",
            body="",
            body_truncated=False,
            state="open",
            draft=False,
            merged=False,
            merged_by=None,
            commits=1,
            merge_commit_sha=None,
            labels=(),
            author="octocat",
            created_at=utc_stamp(FETCHED_AT - timedelta(hours=2)),
            updated_at=utc_stamp(FETCHED_AT - timedelta(minutes=5)),
            merged_at=None,
            closed_at=None,
            base=PullSide(ref="main", sha="a" * 40, repository="octo/demo"),
            head=PullSide(ref=f"feat-{number}", sha=f"{number:040x}", repository="octo/demo"),
            html_url=f"{CANONICAL}/pull/{number}",
        ),
        issue_comments=(),
        reviews=(),
        review_comments=(),
        comparison=None,
        truncated=Truncation(
            issue_comments=False,
            reviews=False,
            review_comments=False,
            text=False,
        ),
        unavailable={},
    )


_TIMELINE_RECORD = _sample_record(PULL)
_TIMELINE_REVISION = pull_route._record_revision(  # pyright: ignore[reportPrivateUsage]
    _TIMELINE_RECORD.model_dump(mode="json")
)


def _with_timeline_record(repository: ListedRepository) -> None:
    write_pull_record(repository.home, repository.slug, _TIMELINE_RECORD)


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
    "a pull request's timeline": lambda repository, coordinator: (
        pull_timeline.start_timeline_refresh(
            ServedPulls(repository),
            coordinator,
            pull_timeline.TimelineRequest(number=PULL, record_revision=_TIMELINE_REVISION),
            wanted="due",
        )
    ),
}


def _limited(repository: ListedRepository) -> None:
    """GitHub's limit, met by the build that kept this store, and known from it alone."""

    _with_timeline_record(repository)
    stamp = PullRefreshStamp(
        outcome="rate_limited", at=utc_stamp(FETCHED_AT), reset_at="2099-01-01T00:00:00Z"
    )
    home, slug = repository.home, repository.slug
    pull_list.write_list_refresh(home, slug, "all", stamp)
    pull_list.write_files_refresh(home, slug, PULL, stamp)
    pull_commits.write_commits_refresh(home, slug, PULL, stamp)
    assert (
        pull_timeline._publish(  # pyright: ignore[reportPrivateUsage]
            home,
            slug,
            repository.source,
            PULL,
            _TIMELINE_REVISION,
            pull_timeline._Timeline(  # pyright: ignore[reportPrivateUsage]
                record_revision=_TIMELINE_REVISION,
                state="complete",
                events=(),
            ),
        )
        is not None
    )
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
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    pull_timeline.forget()
    repository = _repository(tmp_path / "home")
    built_apart(
        repository,
        source_pulls_directory(SLUG),
        _filled([1, 2], then=_limited if limited else _with_timeline_record),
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


def test_a_list_probe_leaves_saw_and_issue_vouch_untouched_when_the_catalog_stays_in_use(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A catalog in use after GitHub answers must neither poison ``probe.saw`` nor drop
    ``probe.issue_checked_at``."""

    row_stamp = str(generated_item(2)["updated_at"])
    vouch = utc_stamp(FETCHED_AT)
    probe = pull_list_probe.ListProbe()
    probe.issue_checked_at = vouch

    async def fake_get(_path: str) -> tuple[pull_list_probe.FirstRow, bool]:
        return (2, row_stamp), True

    monkeypatch.setattr(probe, "_get", fake_get)
    with monkeypatch.context() as now:
        now.setattr(catalog_wait, "DIR_LOCK_TIMEOUT_S", 0.05)
        now.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.01)
        with _another_thread_at(repository, source_pulls_catalog(SLUG)):
            asyncio.run(probe._run(repository))  # pyright: ignore[reportPrivateUsage]
    assert probe.saw is None
    assert probe.issue_saw is None
    assert probe.checked_at is None
    assert probe.issue_checked_at == vouch
    assert probe.last_probe_outcome == "ok"

    # Once the catalog frees up during the probe's wait, it confirms the row is unchanged.
    another = _AnotherThread(repository, source_pulls_catalog(SLUG))
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.01)

    async def run_and_release() -> None:
        task = asyncio.create_task(probe._run(repository))  # pyright: ignore[reportPrivateUsage]
        await asyncio.sleep(0.1)
        assert probe.saw is None
        another.leave()
        await task

    another.come()
    try:
        asyncio.run(run_and_release())
    finally:
        another.leave()
    assert probe.saw is None
    assert probe.checked_at == vouch


def test_a_timeline_refresh_does_not_record_succeeded_when_publish_meets_a_busy_catalog(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If ``_publish`` cannot reach the catalog, ``refresh_timeline`` never marks the
    refresh ``succeeded`` so a later ask persists the timeline cleanly."""

    served = ServedPulls(repository)
    ask = pull_timeline.TimelineRequest(number=PULL, record_revision=_TIMELINE_REVISION)
    another = _AnotherThread(repository, source_pulls_catalog(SLUG))
    hold_on_publish = True

    async def fake_graphql(
        _query: str, _variables: dict[str, Any], **_kwargs: Any
    ) -> dict[str, Any]:
        if hold_on_publish:
            another.come()
        return {
            "viewer": {"login": READER},
            "repository": {
                "nameWithOwner": "octo/demo",
                "pullRequest": {
                    "number": PULL,
                    "baseRefName": _TIMELINE_RECORD.pull.base.ref,
                    "headRefOid": _TIMELINE_RECORD.pull.head.sha,
                    "body": "",
                    "lastEditedAt": None,
                    "reactionGroups": [],
                    "closingIssuesReferences": {"nodes": []},
                    "reviewThreads": {"nodes": []},
                    "timelineItems": {
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                        "nodes": [],
                    },
                },
            },
        }

    monkeypatch.setattr(pull_timeline, "gh_graphql", fake_graphql)
    with monkeypatch.context() as now:
        now.setattr(catalog_wait, "DIR_LOCK_TIMEOUT_S", 0.05)
        now.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.01)
        try:
            asyncio.run(pull_timeline.refresh_timeline(served, ask))
        finally:
            another.leave()

    unpersisted = pull_timeline.timeline_envelope(
        served, None, number=PULL, record_revision=_TIMELINE_REVISION
    )
    assert unpersisted["state"] == "unavailable"
    assert unpersisted["last_refresh"] is None

    hold_on_publish = False
    asyncio.run(pull_timeline.refresh_timeline(served, ask))
    persisted = pull_timeline.timeline_envelope(
        served, None, number=PULL, record_revision=_TIMELINE_REVISION
    )
    assert persisted["state"] == "complete"
    assert persisted["last_refresh"]["outcome"] == "succeeded"


def test_online_warming_defers_status_and_stack_member_checks_while_the_catalog_is_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``warm_offline_caches`` and ``_warming_due`` defer instead of firing GitHub calls
    when status or stack-member catalog checks meet a busy catalog."""

    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    repository = _repository(tmp_path / "home")
    stamp = utc_stamp(FETCHED_AT)
    rec10 = _sample_record(10)
    rec11 = _sample_record(11)

    def seed_warm(apart: ListedRepository) -> None:
        seed_catalog(apart, [generated_item(10), generated_item(11)], fetched_at=stamp)
        write_pull_record(apart.home, apart.slug, rec10)
        write_pull_record(apart.home, apart.slug, rec11)
        status = PullStatus(
            number=10,
            head=rec10.pull.head.sha,
            base_ref=rec10.pull.base.ref,
            observed_at=stamp,
            observed_by="read",
            conflicts="mergeable",
            merge_state="clean",
            checks=ChecksSummary(
                state="success",
                counts={bucket: int(bucket == "pass") for bucket in BUCKETS},
                listed_at=stamp,
            ),
        )
        assert pull_catalog.write_pull_status(apart, status)
        assert write_pull_checks(
            apart.home,
            apart.slug,
            PullChecks(
                number=10,
                head=rec10.pull.head.sha,
                observed_at=stamp,
                items=(),
                truncated=False,
            ),
        )
        snapshot = StackSnapshot(
            source=CANONICAL,
            reader=f"gh:{READER}",
            fetched_at=stamp,
            complete=True,
            pages=(
                StackPage(
                    etag=None,
                    has_next=False,
                    stacks=(NativeStack(number=10, base_ref="main", open=True, pulls=(10, 11)),),
                ),
            ),
        )
        assert publish_stacks(
            apart,
            None,
            snapshot,
            PullRefreshStamp(outcome="succeeded", at=stamp, reader=f"gh:{READER}"),
        )

    built_apart(repository, source_pulls_directory(SLUG), seed_warm)
    served = ServedPulls(repository)
    coordinator = RefreshCoordinator()
    host = SimpleNamespace(pulls=served, coordinator=coordinator, running=lambda _n: False)
    lane = pull_prefetch.Lane(warm_candidates=(10,))

    status_calls: list[int] = []
    record_calls: list[int] = []

    async def fake_keep_pull_status(
        _published: Any, _owner: str, _repo: str, number: int, **_kwargs: Any
    ) -> object:
        status_calls.append(number)
        return SimpleNamespace(number=number)

    async def fake_record(_host: Any, _lane: Any, item: Any) -> str:
        record_calls.append(item.number)
        return "refreshed"

    monkeypatch.setattr(
        "metabrowser.builtin_plugins.github.pull_status_read.keep_pull_status",
        fake_keep_pull_status,
    )
    monkeypatch.setattr(pull_prefetch, "_record", fake_record)

    with monkeypatch.context() as now:
        now.setattr(catalog_wait, "ANSWER_WAIT_S", 0.05)
        now.setattr(catalog_wait, "DIR_LOCK_TIMEOUT_S", 0.05)
        now.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.01)
        with _another_thread_at(repository, source_pulls_catalog(SLUG)):
            assert asyncio.run(pull_prefetch._warming_due(served, lane, FETCHED_AT)) is False  # pyright: ignore[reportPrivateUsage]
            summary = asyncio.run(
                pull_prefetch.warm_offline_caches(None, host, lane, record_numbers=(10,))  # pyright: ignore[reportArgumentType]
            )
            assert summary == pull_prefetch.WarmSummary()
            assert lane.warmed_at is None
            # Also verify Step 2 (_missing_stack_members) directly when Step 1 is skipped.
            summary_step2 = asyncio.run(
                pull_prefetch.warm_offline_caches(None, host, lane, record_numbers=())  # pyright: ignore[reportArgumentType]
            )
            assert summary_step2 == pull_prefetch.WarmSummary()
            assert lane.warmed_at is None

    assert status_calls == []
    assert record_calls == []
    asyncio.run(coordinator.aclose())


def test_status_scan_look_job_waits_for_the_catalog_before_starting_a_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``_look_job`` runs ``_scan_inputs_with_hold`` in ``decide_again`` so a newer stamp
    saved on disk is not masked by an older in-memory stamp while the catalog is busy."""

    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    repository = _repository(tmp_path / "home")
    newer_stamp = pull_status_scan.ScanStamp(
        outcome="succeeded",
        started_at=utc_stamp(FETCHED_AT),
        at=utc_stamp(FETCHED_AT),
        trigger="periodic",
        pages=1,
        rows=2,
        cost=1,
        unknown=0,
        next_at="2099-01-01T00:00:00Z",
        reader=f"gh:{READER}",
        bases={"main": "2" * 40},
    )

    def seed_stamp(apart: ListedRepository) -> None:
        pull_status_scan.write_scan_stamp(apart.home, apart.slug, newer_stamp)

    built_apart(repository, source_pulls_directory(SLUG), _filled([1, 2], then=seed_stamp))
    started = _jobs(monkeypatch)
    coordinator = RefreshCoordinator()
    scan = pull_status_scan.StatusScan(repository.source)
    scan.remember(
        pull_status_scan.ScanStamp(
            outcome="succeeded",
            started_at=utc_stamp(FETCHED_AT - timedelta(hours=1)),
            at=utc_stamp(FETCHED_AT - timedelta(hours=1)),
            trigger="periodic",
            pages=1,
            rows=2,
            cost=1,
            unknown=0,
            next_at=utc_stamp(FETCHED_AT - timedelta(minutes=10)),
            reader=f"gh:{READER}",
            bases={"main": "1" * 40},
        )
    )

    async def fake_base_moved(stamp: pull_status_scan.ScanStamp | None, _git_dir: Any) -> bool:
        return stamp is None or stamp.bases.get("main") != "2" * 40

    monkeypatch.setattr(scan, "base_moved", fake_base_moved)

    # Case 1: catalog stays busy past DIR_LOCK_TIMEOUT_S -> returns cleanly with no scan.
    with monkeypatch.context() as now:
        now.setattr(catalog_wait, "DIR_LOCK_TIMEOUT_S", 0.05)
        now.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.01)
        with _another_thread_at(repository, source_pulls_catalog(SLUG)):
            asyncio.run(
                pull_status_scan._look_job(  # pyright: ignore[reportPrivateUsage]
                    repository, coordinator, scan, f"gh:{READER}", tmp_path
                )
            )
    assert started == []
    assert "base_moved" not in scan.pending

    # Case 2: catalog releases during wait -> reads newer disk stamp and starts no scan.
    another = _AnotherThread(repository, source_pulls_catalog(SLUG))
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.01)

    async def wait_and_release() -> None:
        task = asyncio.create_task(
            pull_status_scan._look_job(  # pyright: ignore[reportPrivateUsage]
                repository, coordinator, scan, f"gh:{READER}", tmp_path
            )
        )
        await asyncio.sleep(0.1)
        another.leave()
        await task

    another.come()
    try:
        asyncio.run(wait_and_release())
    finally:
        another.leave()
    assert started == []
    assert "base_moved" not in scan.pending
    asyncio.run(coordinator.aclose())


def test_contributors_refresh_waits_for_the_catalog_when_resolving_global_alias_logins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``refresh_contributors`` computes ``_effective_batch_logins`` inside ``decide_again``
    so global-alias logins matched against ``commit_attributions`` are not dropped."""

    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    repository = _repository(tmp_path / "home")
    email_hash = hash_email("alice@example.com")
    stamp_at = utc_stamp(FETCHED_AT - timedelta(hours=2))

    def seed_attribution(apart: ListedRepository) -> None:
        assert publish_contributors(
            apart,
            reader=f"gh:{READER}",
            attributions=[
                CommitAttributionWrite(
                    oid="c" * 40,
                    login=None,
                    email_hash=email_hash,
                    status="resolved",
                    resolved_at=stamp_at,
                )
            ],
            profiles=(),
            stamp=PullRefreshStamp(outcome="succeeded", at=stamp_at, reader=f"gh:{READER}"),
        )

    built_apart(repository, source_pulls_directory(SLUG), _filled([1, 2], then=seed_attribution))
    monkeypatch.setattr(
        contributors,
        "_active_aliases",
        lambda _repo, aliases=None: ResolvedContributorAliases(
            by_email_hash={email_hash: "alice"},
            by_git_id={},
            digest="test-alias-digest",
            repo_email_hashes=frozenset(),
        ),
    )
    asked = _github(monkeypatch)
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.01)

    # Case 1: catalog stays busy -> returns cleanly with zero GitHub calls.
    with monkeypatch.context() as now:
        now.setattr(catalog_wait, "DIR_LOCK_TIMEOUT_S", 0.05)
        with _another_thread_at(repository, source_pulls_catalog(SLUG)):
            asyncio.run(contributors.refresh_contributors(repository))
    assert asked == []

    # Case 2: catalog releases during wait -> resolves global alias login and asks GitHub.
    another = _AnotherThread(repository, source_pulls_catalog(SLUG))
    early: list[object] = []

    def leave() -> None:
        early.extend(asked)
        another.leave()

    another.come()
    asyncio.run(
        _run(
            _of_the_repository(contributors.refresh_contributors),
            repository,
            after_s=0.2,
            then=leave,
        )
    )
    assert early == []
    assert asked != []


def test_degraded_plugin_error_for_busy_catalog_keeps_no_store(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Degrading a plugin's ``503 cache_busy`` into HTTP 200 ``plugin_error`` preserves
    ``Cache-Control: no-store``."""

    plugin = _try_load_plugin(
        Path(metabrowser.__file__).parent / "builtin_plugins/github", source="builtin"
    )
    assert isinstance(plugin, LoadedPlugin)
    app = Starlette(
        routes=[Route("/api/plugin/github/pulls", _make_data_hook_handler(plugin, "pulls"))],
        lifespan=lifespan_refresh,
    )
    monkeypatch.setattr(catalog_wait, "ANSWER_WAIT_S", 0.05)
    with TestClient(app) as client, _another_thread_at(repository, source_pulls_catalog(SLUG)):
        answer = client.get("/api/plugin/github/pulls")
    assert answer.status_code == 200
    assert answer.json()["type"] == "plugin_error"
    assert answer.headers["cache-control"] == "no-store"


def test_pulls_refresh_does_not_race_newly_started_status_scan_into_status_scan_at(
    repository: ListedRepository, routes: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``pulls_refresh_handler`` snapshots ``status_scan_at`` before ``ask_status_scan``
    starts the background status scan so a fast scan cannot stamp its own ``202`` reply."""

    original_start = RefreshCoordinator.start

    def fast_start(
        self: RefreshCoordinator, key: str, work: Callable[[], Coroutine[Any, Any, None]], **kw: Any
    ) -> str:
        if key.endswith(":pull-statuses"):

            async def finish_immediately() -> None:
                stamp = pull_status_scan.ScanStamp(
                    outcome="gh_failed",
                    started_at=utc_stamp(FETCHED_AT),
                    at=utc_stamp(FETCHED_AT),
                    trigger="retry",
                    pages=0,
                    rows=0,
                    cost=0,
                    unknown=0,
                    next_at=utc_stamp(FETCHED_AT + timedelta(minutes=1)),
                    reader=f"gh:{READER}",
                    bases={},
                )
                pull_status_scan.status_scan(self, repository.source).remember(stamp)
                pull_status_scan.write_scan_stamp(repository.home, repository.slug, stamp)

            return original_start(self, key, finish_immediately, **kw)
        return "started"

    monkeypatch.setattr(RefreshCoordinator, "start", fast_start)
    answer = routes.post(PULLS_REFRESH, json={"retry": True})
    assert answer.status_code == 202
    body = answer.json()
    assert body["status_scan"] == "started"
    assert body["status_scan_at"] is None
