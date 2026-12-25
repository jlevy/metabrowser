"""The ``hold`` every repository snapshot's envelope carries, and the ask it explains.

Repository metadata, activity, releases, and contributors each decide whether an ask reads
GitHub (``refresh_wanted``) and say in their envelope when an automatic one would be
refused (``hold``, :class:`.repository_snapshot.RefreshHold`). Both come from one verdict,
so under every hold the envelope names it exactly when the ask is refused, and with none
the ask goes ahead; ``/api/updates`` reports held GitHub activity as ``held``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, get_args

import pytest

from metabrowser.builtin_plugins.github import (
    activity,
    contributors,
    gh_budget,
    pull_list,
    releases,
    repo_metadata,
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


def _self_ceiling(_repository: ListedRepository, _snapshot: Snapshot) -> None:
    gh_budget.spent(gh_budget.AUTOMATIC_CORE_PER_HOUR, now=FETCHED_AT)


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
