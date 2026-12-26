"""The ``hold`` every repository snapshot's envelope carries, and the ask it explains.

Repository metadata, activity, releases, and contributors each decide whether an ask reads
GitHub (``refresh_wanted``) and say in their envelope when an automatic one would be
refused (``hold``, :class:`.repository_snapshot.RefreshHold`). Both come from one verdict,
so under every hold the envelope names it exactly when the ask is refused, and with none
the ask goes ahead; ``/api/updates`` reports held GitHub activity as ``held``.

Every envelope's ``hold`` answers the page's own automatic ask, whichever ask it answers:
a ``POST`` held as that ask would be names the hold it met, and a speculative warm-up
refused by its own share names none, since the page's automatic ask would go ahead; its
``refresh: "not_due"`` tells the warm-up its own verdict.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, get_args

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from metabrowser.builtin_plugins.github import (
    activity,
    contributors,
    gh_budget,
    pull_list,
    releases,
    repo_metadata,
    sidekick,
)
from metabrowser.builtin_plugins.github.activity import (
    ActivityView,
    GithubActivityUpdateSource,
    _SharedUpdatesSnapshot,  # pyright: ignore[reportPrivateUsage]
)
from metabrowser.builtin_plugins.github.contributors import (
    ContributorsRefreshRequest,
    ContributorsView,
)
from metabrowser.builtin_plugins.github.gh_lists import utc_stamp
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from metabrowser.builtin_plugins.github.releases import ReleasesView
from metabrowser.builtin_plugins.github.repo_metadata import RepoMetadataView
from metabrowser.builtin_plugins.github.repository_snapshot import (
    HOLD_REASONS,
    HoldReason,
    Unwritten,
)
from metabrowser.mirror_refresh import RefreshCoordinator, StartedOrJoined
from metabrowser.updates.models import UpdatesScope, UpdatesWindow
from metabrowser.updates.registry import UpdateSourceRequest
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import CANONICAL, FETCHED_AT

SOURCE = FixtureSource("https", CANONICAL)
RESET = FETCHED_AT + timedelta(hours=1)
OID = "a" * 40


@dataclass(frozen=True)
class Snapshot:
    """One repository snapshot: the resource it spends, its envelope, and its ask."""

    resource: str
    envelope: Callable[[ListedRepository], Any]
    wanted: Callable[[ListedRepository, bool], bool]
    unwritten: Unwritten


SNAPSHOTS = {
    "repo_metadata": Snapshot(
        "graphql",
        lambda r: repo_metadata.repo_metadata_envelope(RepoMetadataView(r, None, False)),
        lambda r, retry: repo_metadata.refresh_wanted(r, retry=retry),
        repo_metadata._UNWRITTEN,  # pyright: ignore[reportPrivateUsage]
    ),
    "activity": Snapshot(
        "core",
        lambda r: activity.activity_envelope(ActivityView(r, None, False, False)),
        lambda r, retry: activity.refresh_wanted(r, retry=retry),
        activity._UNWRITTEN,  # pyright: ignore[reportPrivateUsage]
    ),
    "releases": Snapshot(
        "core",
        lambda r: releases.releases_envelope(ReleasesView(r, None, False)),
        lambda r, retry: releases.refresh_wanted(r, retry=retry),
        releases._UNWRITTEN,  # pyright: ignore[reportPrivateUsage]
    ),
    "contributors": Snapshot(
        "graphql",
        lambda r: contributors.contributors_envelope(ContributorsView(r, None, False)),
        lambda r, retry: contributors.refresh_wanted(
            r, ContributorsRefreshRequest(sample_oids=(OID,), retry=retry)
        ),
        contributors._UNWRITTEN,  # pyright: ignore[reportPrivateUsage]
    ),
}


def _budget(resource: str, remaining: int) -> None:
    gh_budget.observe(
        {
            "x-ratelimit-limit": "5000",
            "x-ratelimit-remaining": str(remaining),
            "x-ratelimit-reset": str(int(RESET.timestamp())),
            "x-ratelimit-resource": resource,
        },
        resource=resource,
    )


def _catalog_rate_limit(repository: ListedRepository, _snapshot: Snapshot) -> None:
    stamp = PullRefreshStamp(
        outcome="rate_limited", at=utc_stamp(FETCHED_AT), reset_at=utc_stamp(RESET)
    )
    pull_list.write_list_refresh(repository.home, repository.slug, "all", stamp)


def _process_rate_limit(_repository: ListedRepository, _snapshot: Snapshot) -> None:
    gh_budget.hold(utc_stamp(RESET), now=FETCHED_AT)


def _graphql_floor(_repository: ListedRepository, _snapshot: Snapshot) -> None:
    _budget("graphql", 100)


def _core_floor(_repository: ListedRepository, _snapshot: Snapshot) -> None:
    _budget("core", 100)


def _self_ceiling(_repository: ListedRepository, snapshot: Snapshot) -> None:
    limit = (
        gh_budget.AUTOMATIC_GRAPHQL_PER_HOUR
        if snapshot.resource == "graphql"
        else gh_budget.AUTOMATIC_CORE_PER_HOUR
    )
    gh_budget.spent(limit, now=FETCHED_AT, resource=snapshot.resource)


def _backoff(repository: ListedRepository, snapshot: Snapshot) -> None:
    failed = PullRefreshStamp(outcome="network_error", message="offline", at=utc_stamp(FETCHED_AT))
    snapshot.unwritten.remember(repository, failed)


# Each condition, the reason it holds a snapshot spending which resources for, whether it
# holds a reader's own retry too, and the time it names.
CONDITIONS: dict[
    str, tuple[Callable[[ListedRepository, Snapshot], None], HoldReason, set[str], bool]
] = {
    "catalog rate limit": (_catalog_rate_limit, "rate_limit", {"core", "graphql"}, True),
    "process rate limit": (_process_rate_limit, "rate_limit", {"core", "graphql"}, False),
    "graphql floor": (_graphql_floor, "budget_floor", {"graphql"}, False),
    "core floor": (_core_floor, "budget_floor", {"core"}, False),
    "self ceiling": (_self_ceiling, "self_ceiling", {"core", "graphql"}, False),
    "backoff": (_backoff, "backoff", {"core", "graphql"}, False),
}


@pytest.fixture
def repository(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


def test_every_admission_refusal_names_a_hold_reason() -> None:
    assert set(HOLD_REASONS) == set(get_args(gh_budget.AdmissionReason.__value__))
    assert set(HOLD_REASONS.values()) | {"backoff"} == set(get_args(HoldReason.__value__))


@pytest.mark.parametrize("name", SNAPSHOTS)
def test_with_nothing_held_nothing_is_named_and_the_ask_goes_ahead(
    repository: ListedRepository, name: str
) -> None:
    snapshot = SNAPSHOTS[name]
    assert snapshot.envelope(repository)["hold"] is None
    assert snapshot.wanted(repository, False)


@pytest.mark.parametrize("name", SNAPSHOTS)
@pytest.mark.parametrize("condition", CONDITIONS)
def test_the_envelope_names_a_hold_exactly_when_the_ask_is_refused(
    repository: ListedRepository, name: str, condition: str
) -> None:
    snapshot = SNAPSHOTS[name]
    arrange, reason, resources, holds_retry = CONDITIONS[condition]
    arrange(repository, snapshot)
    hold = snapshot.envelope(repository)["hold"]
    held = snapshot.resource in resources
    assert (hold is not None) is held
    assert snapshot.wanted(repository, False) is not held
    assert snapshot.wanted(repository, True) is not (held and holds_retry)
    if hold is not None:
        assert hold["reason"] == reason
        if reason == "self_ceiling":
            assert hold["retry_at"] is None
        else:
            assert hold["retry_at"] is not None
            assert pull_list.parse_stamp(hold["retry_at"]) > FETCHED_AT


@pytest.mark.parametrize("name", SNAPSHOTS)
def test_a_running_job_is_never_held(repository: ListedRepository, name: str) -> None:
    _catalog_rate_limit(repository, SNAPSHOTS[name])
    running: dict[str, Any] = {
        "repo_metadata": lambda: repo_metadata.repo_metadata_envelope(
            RepoMetadataView(repository, None, True)
        ),
        "activity": lambda: activity.activity_envelope(ActivityView(repository, None, True, False)),
        "releases": lambda: releases.releases_envelope(ReleasesView(repository, None, True)),
        "contributors": lambda: contributors.contributors_envelope(
            ContributorsView(repository, None, True)
        ),
    }
    assert running[name]()["hold"] is None


def _github_activity_coverage(repository: ListedRepository) -> tuple[str, str | None]:
    now_s = int(FETCHED_AT.timestamp())
    result = asyncio.run(
        GithubActivityUpdateSource(_SharedUpdatesSnapshot(repository)).read(
            UpdateSourceRequest(
                location=None,
                repo_context=None,
                window=UpdatesWindow.d30,
                scope=UpdatesScope.default,
                since_s=now_s - 30 * 86_400,
                until_s=None,
                now_s=now_s,
            )
        )
    )
    return result.coverage.state, result.coverage.reason


def test_updates_report_held_github_activity_as_held_not_pending(
    repository: ListedRepository,
) -> None:
    assert _github_activity_coverage(repository) == ("pending", "not_cached")
    _core_floor(repository, SNAPSHOTS["activity"])
    assert _github_activity_coverage(repository) == ("held", "budget_floor")


# Each snapshot's refresh route: its handler, the view it serves, the key its answer names,
# and the body of the page's automatic ask.
ROUTES: dict[str, tuple[Any, Callable[[ListedRepository], Any], str, dict[str, Any]]] = {
    "repo_metadata": (
        sidekick.repo_metadata_refresh_handler,
        lambda r: RepoMetadataView(r, _IdleCoordinator(), False),
        "repo_metadata",
        {},
    ),
    "activity": (
        sidekick.activity_refresh_handler,
        lambda r: ActivityView(r, _IdleCoordinator(), False, False),
        "activity",
        {},
    ),
    "releases": (
        sidekick.releases_refresh_handler,
        lambda r: ReleasesView(r, _IdleCoordinator(), False),
        "releases",
        {},
    ),
    "contributors": (
        sidekick.contributors_refresh_handler,
        lambda r: ContributorsView(r, _IdleCoordinator(), False),
        "contributors",
        {"sample_oids": [OID]},
    ),
}
VIEWS = {
    "repo_metadata": (repo_metadata, "repo_metadata_view"),
    "activity": (activity, "activity_view"),
    "releases": (releases, "releases_view"),
    "contributors": (contributors, "contributors_view"),
}


class _IdleCoordinator(RefreshCoordinator):
    """A coordinator running no job, which a held ask never asks to start one."""

    def start(
        self, key: str, work: Callable[[], Awaitable[None]], *, network: bool = True
    ) -> StartedOrJoined:
        raise AssertionError(f"a held ask started a refresh of {key}")


def _post(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    """What the snapshot's refresh route answers *body*, served over *repository*."""

    handler, view, _key, _ask = ROUTES[name]
    module, attribute = VIEWS[name]
    monkeypatch.setattr(module, attribute, lambda _app, **_kw: view(repository))

    async def resolved(_request: object) -> None:
        return None

    monkeypatch.setattr(sidekick, "_resolve", resolved)
    app = Starlette(routes=[Route("/refresh", handler, methods=["POST"])])
    with TestClient(app) as client:
        response = client.post("/refresh", json=body)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(
    ("name", "condition"),
    [
        (name, condition)
        for name, snapshot in SNAPSHOTS.items()
        for condition, (_arrange, _reason, resources, _retry) in CONDITIONS.items()
        if snapshot.resource in resources
    ],
)
def test_a_post_held_as_the_pages_automatic_ask_names_the_hold_it_met(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, name: str, condition: str
) -> None:
    snapshot = SNAPSHOTS[name]
    arrange, reason, _resources, _holds_retry = CONDITIONS[condition]
    arrange(repository, snapshot)
    _handler, _view, key, ask = ROUTES[name]
    answer = _post(repository, monkeypatch, name, ask)
    assert answer["refresh"] == "not_due"
    hold = answer[key]["hold"]
    assert hold is not None and hold["reason"] == reason
    assert hold == snapshot.envelope(repository)["hold"]


@pytest.mark.parametrize("name", ["activity", "releases", "contributors"])
def test_a_warm_up_refused_by_its_own_share_leaves_the_pages_ask_unheld(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    resource = SNAPSHOTS[name].resource
    limit = (
        gh_budget.SPECULATIVE_GRAPHQL_PER_HOUR
        if resource == "graphql"
        else gh_budget.SPECULATIVE_CORE_PER_HOUR
    )
    with gh_budget.speculative():
        gh_budget.spent(limit, now=FETCHED_AT, resource=resource)
    _handler, _view, key, ask = ROUTES[name]
    answer = _post(repository, monkeypatch, name, {**ask, "speculative": True})
    # The warm-up hears its own refusal; the envelope says what the page's ask meets.
    assert answer["refresh"] == "not_due"
    assert answer[key]["hold"] is None
    assert SNAPSHOTS[name].envelope(repository)["hold"] is None
    assert SNAPSHOTS[name].wanted(repository, False)
