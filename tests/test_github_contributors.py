"""Tests for GitHub contributor identity unification, user profiles, and SQLite PR stats (schema v8)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sqlite3
import stat
import time
from collections.abc import Generator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser import paths_safe
from metabrowser.builtin_plugins.github import (
    contributors,
    gh,
    gh_budget,
    gh_lanes,
    pull_catalog,
    pull_list,
)
from metabrowser.builtin_plugins.github.contributors import (
    ABSENT_COMMIT_FRESH_FOR_S,
    CONTRIBUTORS_ROUTE,
    MAX_CONTRIBUTOR_LOGIN_JOBS,
    MAX_CONTRIBUTORS_REFRESH_REQUEST_BYTES,
    CommitAttributionWrite,
    ContributorProfile,
    ContributorsRefreshRequest,
    ContributorsView,
    build_commit_profiles_query,
    build_user_profiles_query,
    compute_profile_revision,
    contributors_envelope,
    contributors_job_key,
    contributors_login_job_key,
    contributors_refresh_request,
    git_id_from_email_hash,
    hash_email,
    parse_commit_profiles,
    parse_contributors_query,
    parse_user_profile,
    parse_user_profiles,
    publish_contributors,
    read_contributors_snapshot,
    refresh_contributors,
    refresh_wanted,
)
from metabrowser.builtin_plugins.github.gh_lists import UnreadableItemError, utc_stamp
from metabrowser.builtin_plugins.github.pull_catalog import (
    CATALOG_SCHEMA,
    catalog_blob_store,
    catalog_heads,
    catalog_search,
    catalog_window,
    read_pull_op,
    read_pull_status,
    read_repo_op,
    upgrade_catalog,
    write_pull_op,
    write_pull_status,
    write_repo_op,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import (
    PullRefreshStamp,
    clear_pulls,
    escaped_size,
)
from metabrowser.builtin_plugins.github.pull_status import BUCKETS, ChecksSummary, PullStatus
from metabrowser.builtin_plugins.github.pull_status_scan import ScanStamp, write_scan_stamp
from metabrowser.builtin_plugins.github.repo_metadata import (
    parse_repo_pulse_meta,
    publish_repo_metadata,
    read_repo_metadata,
)
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.paths import source_pulls_directory
from metabrowser.git.pulse import contributor_id_for
from metabrowser.server import app
from metabrowser.settings import CONTRIBUTOR_PROFILE_BATCH_SIZE, CONTRIBUTOR_PROFILES_TTL_S
from metabrowser.source import reset_source_session
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import (
    ANOTHER_READER,
    CANONICAL,
    FETCHED_AT,
    READER,
    Origin,
    account,
    clone_checkout,
    contributor_profiles_entries,
    contributor_user_node,
    head_item,
    install_fake_gh,
    logged_gh_calls,
    make_released_catalog,
    make_v3_catalog,
    make_v4_catalog,
    make_v5_catalog,
    make_v6_catalog,
    make_v7_catalog,
    ok,
    repo_metadata_data,
    seed_catalog,
)

SOURCE = FixtureSource("https", CANONICAL)
STAMP = FETCHED_AT.isoformat().replace("+00:00", "Z")
OID_ALICE = "a" * 40
OID_UNLINKED = "b" * 40
OID_UNPUSHED = "c" * 40
OID_ALICE_2 = "d" * 40


def _fingerprint(directory: Path) -> set[tuple[str, int, bytes, int]]:
    return {
        (
            path.relative_to(directory).as_posix(),
            stat.S_IMODE(path.stat().st_mode),
            path.read_bytes(),
            path.stat().st_mtime_ns,
        )
        for path in directory.rglob("*")
        if path.is_file()
    }


def _catalog_path(repository: ListedRepository) -> Path:
    return repository.home / pull_catalog._relative(repository.slug)  # pyright: ignore[reportPrivateUsage]


def _later(monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT + timedelta(seconds=seconds))


@contextlib.contextmanager
def _serving(root: Path) -> Generator[TestClient]:
    previous = paths_safe.ROOT_DIR
    reset_source_session()
    paths_safe._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    try:
        with TestClient(app) as client:
            yield client
    finally:
        reset_source_session()
        paths_safe._set_root_dir(previous)  # pyright: ignore[reportPrivateUsage]


def _gh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    api: dict[str, Any],
    *,
    login: str = READER,
    api_failure: dict[str, Any] | None = None,
    latency_ms: list[list[Any]] | None = None,
) -> None:
    answers: dict[str, Any] = {"auth": account(login), "api": api, "api_failure": api_failure}
    if latency_ms is not None:
        answers["latency_ms"] = latency_ms
    for key, value in install_fake_gh(tmp_path, answers).items():
        monkeypatch.setenv(key, value)


def _wait_for_settle(
    client: TestClient, *, route: str = CONTRIBUTORS_ROUTE, timeout_s: float = 15.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while True:
        response = client.get(route)
        assert response.status_code == 200
        body = response.json()
        if not body["refreshing"]:
            return body
        assert time.monotonic() < deadline, "contributors refresh job did not settle in time"
        time.sleep(0.02)


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


# ── Query admissibility, sanitization, and email privacy ──────────────────────


def test_graphql_queries_are_admitted_and_use_repository_owner() -> None:
    for size in range(1, CONTRIBUTOR_PROFILE_BATCH_SIZE + 1):
        q_commits = build_commit_profiles_query(size)
        q_users = build_user_profiles_query(size)
        assert gh._is_one_read_only_query(q_commits) is True  # pyright: ignore[reportPrivateUsage]
        assert gh._is_one_read_only_query(q_users) is True  # pyright: ignore[reportPrivateUsage]
        assert "repositoryOwner(login:" in q_users
        assert "user(login:" not in q_users
        assert "author { email user {" in q_commits
        assert "email name user" not in q_commits
    for bad in (0, CONTRIBUTOR_PROFILE_BATCH_SIZE + 1):
        with pytest.raises(ValueError):
            build_commit_profiles_query(bad)
        with pytest.raises(ValueError):
            build_user_profiles_query(bad)


def test_parse_user_profile_sanitizes_urls_bounds_text_and_sizes_avatars() -> None:
    raw = contributor_user_node(
        "octocat",
        name="N" * 400,
        bio="B" * 4000,
        company="C" * 400,
        location="L" * 400,
        avatar_url="https://avatars.githubusercontent.com/u/583231?v=4&s=460",
        website_url="javascript:alert(1)",
        url="https://github.com/octocat",
        followers=42,
        public_repos=18,
        created_at="2015-01-01T02:00:00+02:00",
    )
    profile = parse_user_profile(raw)
    assert profile is not None
    assert profile.avatar_url == "https://avatars.githubusercontent.com/u/583231?s=40"
    assert profile.avatar_url_large == "https://avatars.githubusercontent.com/u/583231?s=80"
    assert profile.website_url is None
    assert profile.html_url == "https://github.com/octocat"
    assert profile.created_at == "2015-01-01T00:00:00Z"
    assert profile.bio is not None and escaped_size(profile.bio) <= 2048
    assert profile.name is not None and escaped_size(profile.name) <= 256
    assert profile.company is not None and escaped_size(profile.company) <= 256
    assert profile.location is not None and escaped_size(profile.location) <= 256
    assert profile.is_bot is False

    # Bare domain without http(s) is rejected; clean https passes; bot detected by [bot] or /in/.
    bot_raw = contributor_user_node(
        "dependabot[bot]",
        avatar_url="https://avatars.githubusercontent.com/in/29110?v=4",
        website_url="example.com",
        url="data:text/html,evil",
    )
    bot = parse_user_profile(bot_raw)
    assert bot is not None
    assert bot.is_bot is True
    assert bot.website_url is None
    assert bot.html_url is None
    assert bot.avatar_url == "https://avatars.githubusercontent.com/in/29110?s=40"
    assert bot.avatar_url_large == "https://avatars.githubusercontent.com/in/29110?s=80"


def test_email_hash_matches_local_git_contributor_id_and_never_stores_raw_email(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret_email = "Private.Alice+work@Example.ORG"
    expected_git_id = contributor_id_for("Alice", secret_email)
    digest = hash_email(secret_email)
    assert git_id_from_email_hash(digest) == expected_git_id
    assert hash_email("") == ""
    assert hash_email(None) == ""
    assert git_id_from_email_hash("") is None

    alice = contributor_user_node("octocat", name="Alice")
    api = contributor_profiles_entries(
        commits={
            OID_ALICE: {
                "oid": OID_ALICE,
                "author": {"email": secret_email, "name": "Alice", "user": alice},
            }
        }
    )
    _gh(tmp_path, monkeypatch, api)
    asyncio.run(refresh_contributors(repository, sample_oids=(OID_ALICE,)))
    LOCAL_SQLITE_POOL.close_all()

    raw_db = _catalog_path(repository).read_bytes().lower()
    assert b"private.alice" not in raw_db
    assert b"example.org" not in raw_db

    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    env = contributors_envelope(view)
    assert env["attributions_by_oid"] == {OID_ALICE: "octocat"}
    assert env["attributions_by_git_id"] == {expected_git_id: "octocat"}
    assert "private.alice" not in json.dumps(env).lower()


# ── CATALOG_SCHEMA = 1/3/4/5/6/7 -> 8 migration & RO zero-side-effect tests ───


@pytest.mark.parametrize("legacy_version", [1, 3, 4, 5, 6, 7])
def test_in_place_upgrade_to_v8_preserves_all_existing_tables_and_fts(
    repository: ListedRepository, legacy_version: int
) -> None:
    items = [
        {
            **head_item(
                1, "feat/auth", "Auth token update", draft=True, head_repository="octo/demo"
            ),
            "user": {
                "login": "octocat",
                "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
            },
        },
        {
            **head_item(2, "fix/merge", "Merged release prep", state="closed", merged=True),
            "user": {
                "login": "octocat",
                "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
            },
        },
    ]
    before_state = seed_catalog(repository, items, fetched_at=STAMP)
    status = PullStatus(
        number=1,
        head="a" * 40,
        base_ref="topic",
        observed_at=STAMP,
        observed_by="read",
        conflicts="mergeable",
        merge_state="clean",
        review_decision="approved",
        checks=ChecksSummary(
            state="success", counts={bucket: int(bucket == "pass") for bucket in BUCKETS}
        ),
    )
    assert write_pull_status(repository, status)
    write_pull_op(repository.home, repository.slug, "record_refresh", 1, '{"outcome":"succeeded"}')
    write_repo_op(repository.home, repository.slug, "cores_refresh", '{"outcome":"succeeded"}')
    blob_payload = json.dumps({"schema_version": 1, "kept": True}).encode("utf-8")
    catalog_blob_store(repository.home, repository.slug).put(
        "pull_record", "1", blob_payload, revision="rev-1", reader=f"gh:{READER}", observed_at=STAMP
    )
    meta_payload, meta_rev, _ = parse_repo_pulse_meta(
        repo_metadata_data(), expected_login=READER, fetched_at=STAMP
    )
    assert publish_repo_metadata(
        repository,
        reader=f"gh:{READER}",
        payload=meta_payload,
        revision=meta_rev,
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=f"gh:{READER}"),
    )

    if legacy_version == 1:
        make_released_catalog(repository)
    elif legacy_version == 3:
        make_v3_catalog(repository)
    elif legacy_version == 4:
        make_v4_catalog(repository)
    elif legacy_version == 5:
        make_v5_catalog(repository)
    elif legacy_version == 6:
        make_v6_catalog(repository)
    else:
        make_v7_catalog(repository)

    path = _catalog_path(repository)
    with contextlib.closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (legacy_version,)

    # Read-only reads on un-upgraded v1..v7 must make ZERO disk mutations!
    before_disk = _fingerprint(repository.home)
    snap = read_contributors_snapshot(repository)
    assert snap.attributions_by_oid == {}
    assert snap.profiles == {}
    if legacy_version >= 6:
        # Un-upgraded v6/v7 still serves SQLite pulls stats with zero writes!
        assert snap.pulls_by_login == {
            "octocat": {"open": 1, "merged": 1, "closed": 0, "total": 2, "reviews": None}
        }
        heads_ro = catalog_heads(repository)
        assert heads_ro.pulls is not None and [p.number for p in heads_ro.pulls] == [2, 1]
        assert [r["number"] for r in catalog_search(repository, "token")["rows"]] == [1]
    if legacy_version >= 3:
        state_ro, rows_ro, _ = catalog_window(repository.home, repository.slug, "all", limit=10)
        assert state_ro == before_state and len(rows_ro) == 2
        assert read_pull_status(repository.home, repository.slug, 1) == status
    if legacy_version >= 5:
        assert read_pull_op(repository.home, repository.slug, "record_refresh", 1) is not None
        assert read_repo_op(repository.home, repository.slug, "cores_refresh") is not None
        assert (
            catalog_blob_store(repository.home, repository.slug)
            .read_bytes("pull_record", "1", max_bytes=4096)
            .data
            == blob_payload
        )
    if legacy_version == 7:
        meta_ro = read_repo_metadata(repository.home, repository.slug, repository.source)
        assert meta_ro is not None and meta_ro.payload is not None
    assert _fingerprint(repository.home) == before_disk

    # In-place upgrade to v8 preserves every existing table and creates contributor tables.
    assert upgrade_catalog(repository) is True
    LOCAL_SQLITE_POOL.close_all()

    with contextlib.closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert db.execute("PRAGMA user_version").fetchone() == (CATALOG_SCHEMA,)
        assert db.execute("SELECT COUNT(*) FROM pulls").fetchone() == (2,)
        assert db.execute("SELECT COUNT(*) FROM commit_attributions").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM contributor_profiles").fetchone() == (0,)
        db.execute("INSERT INTO pulls_fts(pulls_fts) VALUES('integrity-check')")
        if legacy_version >= 3:
            assert db.execute("SELECT COUNT(*) FROM pull_status").fetchone() == (1,)
        if legacy_version >= 5:
            assert db.execute("SELECT COUNT(*) FROM pull_ops").fetchone() == (1,)
            assert db.execute("SELECT COUNT(*) FROM repo_ops").fetchone() == (1,)
            assert db.execute("SELECT COUNT(*) FROM blob_meta").fetchone() == (1,)
        if legacy_version == 7:
            assert db.execute("SELECT COUNT(*) FROM repo_metadata").fetchone() == (1,)


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory permissions")
@pytest.mark.parametrize("catalog_version", [6, 7, 8])
def test_read_only_chmod_500_cache_zero_wal_shm_side_effects(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    catalog_version: int,
) -> None:
    items = [
        {
            **head_item(7, "feat/ro", "RO check"),
            "user": {
                "login": "octocat",
                "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
            },
        }
    ]
    seed_catalog(repository, items, fetched_at=STAMP)
    if catalog_version == 8:
        alice = contributor_user_node("octocat", name="The Octocat")
        api = contributor_profiles_entries(
            commits={
                OID_ALICE: {
                    "oid": OID_ALICE,
                    "author": {"email": "alice@example.com", "name": "Alice", "user": alice},
                }
            }
        )
        _gh(tmp_path, monkeypatch, api)
        asyncio.run(refresh_contributors(repository, sample_oids=(OID_ALICE,)))
    elif catalog_version == 7:
        make_v7_catalog(repository)
    else:
        make_v6_catalog(repository)
    LOCAL_SQLITE_POOL.close_all()

    pulls_dir = repository.home / source_pulls_directory(repository.slug)
    for sidecar in ("catalog.sqlite3-wal", "catalog.sqlite3-shm"):
        assert not (pulls_dir / sidecar).exists()
    before_disk = _fingerprint(repository.home)
    pulls_dir.chmod(0o500)
    try:
        view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
        env = contributors_envelope(view)
        assert env["pulls_by_login"]["octocat"]["open"] == 1
        if catalog_version == 8:
            assert env["state"] == "current"
            assert env["attributions_by_oid"] == {OID_ALICE: "octocat"}
            assert "octocat" in env["profiles"]
        else:
            assert env["state"] == "stale"
            assert env["attributions_by_oid"] == {}
            assert env["profiles"] == {}
        for sidecar in ("catalog.sqlite3-wal", "catalog.sqlite3-shm"):
            assert not (pulls_dir / sidecar).exists()
    finally:
        pulls_dir.chmod(0o700)
    assert _fingerprint(repository.home) == before_disk


def test_newer_cache_refused_without_modifying_disk_or_calling_gh(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_catalog(repository, [head_item(1, "feat/a", "Keep me")], fetched_at=STAMP)
    LOCAL_SQLITE_POOL.close_all()
    path = _catalog_path(repository)
    with contextlib.closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version = 999")
    before_bytes = path.read_bytes()

    _gh(tmp_path, monkeypatch, contributor_profiles_entries())
    asyncio.run(refresh_contributors(repository, sample_oids=(OID_ALICE,), logins=("octocat",)))

    assert path.read_bytes() == before_bytes
    assert logged_gh_calls(tmp_path) == []
    stamp = contributors.last_refresh(repository.home, repository.source)
    assert stamp is not None and stamp.outcome == "newer_cache"
    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    env = contributors_envelope(view)
    assert env["state"] == "absent" and env["reason"] == "newer_cache"


# ── Tier A commit_attributions, unlinked, unpushed, repositoryOwner ───────────


def test_tier_a_commit_attribution_immutability_unlinked_and_unpushed(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    alice = contributor_user_node("octocat", name="The Octocat")
    commits: dict[str, Any] = {
        OID_ALICE: {
            "oid": OID_ALICE,
            "author": {"email": "alice@example.com", "name": "Alice", "user": alice},
        },
        OID_UNLINKED: {
            "oid": OID_UNLINKED,
            "author": {"email": "bob@example.com", "name": "Bob", "user": None},
        },
        OID_UNPUSHED: None,
    }
    _gh(tmp_path, monkeypatch, contributor_profiles_entries(commits=commits))
    # Requesting both OID_ALICE and login="octocat" in one call spends ONLY 1 GraphQL query
    # because ContributorCommitProfiles delivers octocat's full profile inline!
    asyncio.run(
        refresh_contributors(
            repository,
            sample_oids=(OID_ALICE, OID_UNLINKED, OID_UNPUSHED),
            logins=("octocat",),
        )
    )
    calls = logged_gh_calls(tmp_path)
    assert calls == [
        "gh api user",
        f"gh api graphql contributor-commits oids={OID_ALICE},{OID_UNLINKED},{OID_UNPUSHED}",
    ]

    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    env = contributors_envelope(view)
    assert env["state"] == "current"
    assert env["attributions_by_oid"] == {OID_ALICE: "octocat", OID_UNLINKED: None}
    assert env["attributions_by_git_id"] == {
        contributor_id_for("Alice", "alice@example.com"): "octocat"
    }
    assert OID_UNPUSHED not in env["attributions_by_oid"]

    # Automatic refresh of resolved + unlinked OIDs + fresh login spends 0 gh calls!
    assert not refresh_wanted(
        repository,
        ContributorsRefreshRequest(sample_oids=(OID_ALICE, OID_UNLINKED), logins=("octocat",)),
    )
    asyncio.run(
        refresh_contributors(
            repository,
            sample_oids=(OID_ALICE, OID_UNLINKED),
            logins=("octocat",),
        )
    )
    assert logged_gh_calls(tmp_path) == []

    # Even with retry=True, an already-resolved OID alone is NOT due!
    assert not refresh_wanted(
        repository,
        ContributorsRefreshRequest(sample_oids=(OID_ALICE,), retry=True),
    )

    # The unpushed commit was NOT cached as unlinked. GitHub's answer that it has no such
    # commit is kept for ABSENT_COMMIT_FRESH_FOR_S, so asking again at once spends nothing,
    # though a reader's retry asks whatever is remembered.
    commits[OID_UNPUSHED] = {
        "oid": OID_UNPUSHED,
        "author": {"email": "alice@example.com", "name": "Alice", "user": alice},
    }
    _gh(tmp_path, monkeypatch, contributor_profiles_entries(commits=commits))
    assert not refresh_wanted(repository, ContributorsRefreshRequest(sample_oids=(OID_UNPUSHED,)))
    asyncio.run(refresh_contributors(repository, sample_oids=(OID_ALICE, OID_UNPUSHED)))
    assert logged_gh_calls(tmp_path) == []
    assert OID_UNPUSHED not in contributors_envelope(view)["attributions_by_oid"]
    assert refresh_wanted(
        repository, ContributorsRefreshRequest(sample_oids=(OID_UNPUSHED,), retry=True)
    )

    # Once that time has passed, the commit pushed meanwhile resolves on an automatic refresh.
    _later(monkeypatch, ABSENT_COMMIT_FRESH_FOR_S - 1)
    assert not refresh_wanted(repository, ContributorsRefreshRequest(sample_oids=(OID_UNPUSHED,)))
    _later(monkeypatch, ABSENT_COMMIT_FRESH_FOR_S)
    assert refresh_wanted(repository, ContributorsRefreshRequest(sample_oids=(OID_UNPUSHED,)))
    asyncio.run(refresh_contributors(repository, sample_oids=(OID_ALICE, OID_UNPUSHED)))
    assert logged_gh_calls(tmp_path) == [
        "gh api user (If-None-Match)",
        f"gh api graphql contributor-commits oids={OID_UNPUSHED}",
    ]

    # retry=True re-probes an 'unlinked' OID (while still skipping 'resolved' OID_ALICE!)
    bob = contributor_user_node("bob-dev", name="Bob Dev")
    commits[OID_UNLINKED] = {
        "oid": OID_UNLINKED,
        "author": {"email": "bob@example.com", "name": "Bob", "user": bob},
    }
    _gh(tmp_path, monkeypatch, contributor_profiles_entries(commits=commits))
    assert refresh_wanted(
        repository,
        ContributorsRefreshRequest(sample_oids=(OID_ALICE, OID_UNLINKED), retry=True),
    )
    asyncio.run(refresh_contributors(repository, sample_oids=(OID_ALICE, OID_UNLINKED), retry=True))
    assert logged_gh_calls(tmp_path) == [
        "gh api user (If-None-Match)",
        f"gh api graphql contributor-commits oids={OID_UNLINKED}",
    ]
    after = contributors_envelope(view)
    assert after["attributions_by_oid"][OID_UNLINKED] == "bob-dev"
    assert (
        after["attributions_by_git_id"][contributor_id_for("Bob", "bob@example.com")] == "bob-dev"
    )
    assert "bob-dev" in after["profiles"]


def test_absent_commit_answer_never_replaces_what_github_said_of_the_author(
    repository: ListedRepository,
) -> None:
    """A commit GitHub no longer has says nothing new of an author it once answered for."""
    reader = f"gh:{READER}"
    t0 = utc_stamp(FETCHED_AT)
    t1 = utc_stamp(FETCHED_AT + timedelta(seconds=1))
    t2 = utc_stamp(FETCHED_AT + timedelta(seconds=2))
    answer = {
        "viewer": {"login": READER},
        "repository": {"id": "R_demo", "nameWithOwner": "octo/demo", "c0": None},
    }
    # GitHub answered null for the first commit and nothing at all for the second.
    absent, _profiles = parse_commit_profiles(
        answer,
        requested_oids=(OID_UNPUSHED, OID_ALICE_2),
        expected_login=READER,
        fetched_at=t0,
        repository_id="R_demo",
    )
    assert absent == [
        CommitAttributionWrite(
            oid=OID_UNPUSHED, login=None, email_hash="", status="absent", resolved_at=t0
        )
    ]

    def publish(*writes: CommitAttributionWrite, at: str) -> None:
        assert publish_contributors(
            repository,
            reader=reader,
            attributions=writes,
            profiles=(),
            stamp=PullRefreshStamp(outcome="succeeded", at=at, reader=reader),
        )

    def absent_at(oid: str, at: str) -> CommitAttributionWrite:
        return CommitAttributionWrite(
            oid=oid, login=None, email_hash="", status="absent", resolved_at=at
        )

    publish(
        CommitAttributionWrite(
            oid=OID_ALICE,
            login="octocat",
            email_hash=hash_email("alice@example.com"),
            status="resolved",
            resolved_at=t0,
        ),
        CommitAttributionWrite(
            oid=OID_UNLINKED,
            login=None,
            email_hash=hash_email("bob@example.com"),
            status="unlinked",
            resolved_at=t0,
        ),
        absent_at(OID_UNPUSHED, t0),
        at=t0,
    )
    publish(
        absent_at(OID_ALICE, t1),
        absent_at(OID_UNLINKED, t1),
        absent_at(OID_UNPUSHED, t1),
        at=t1,
    )
    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    env = contributors_envelope(view)
    # The envelope has no key for the absent commit: only a confirmed answer is `null`.
    assert env["attributions_by_oid"] == {OID_ALICE: "octocat", OID_UNLINKED: None}
    assert env["attributions_by_git_id"] == {
        contributor_id_for("Alice", "alice@example.com"): "octocat"
    }

    # The commit, pushed, replaces the absent answer with the author GitHub names.
    publish(
        CommitAttributionWrite(
            oid=OID_UNPUSHED,
            login="octocat",
            email_hash=hash_email("alice@example.com"),
            status="resolved",
            resolved_at=t2,
        ),
        at=t2,
    )
    assert contributors_envelope(view)["attributions_by_oid"][OID_UNPUSHED] == "octocat"


def test_commit_github_lacks_is_asked_for_once_a_freshness_window_through_the_route(
    pull_origin: Origin, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unpushed sample commit costs one query a window, and delays no other commit."""
    home = tmp_path / "home"
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)
    _gh(tmp_path, monkeypatch, contributor_profiles_entries(pull_origin))
    topic, base = pull_origin["topic"], pull_origin["base"]

    def asked_github() -> list[str]:
        return [call for call in logged_gh_calls(tmp_path) if "contributor-commits" in call]

    with _serving(checkout) as client:

        def ask(**body: Any) -> str:
            answer = client.post(
                "/api/plugin/github/contributors-refresh",
                json=body,
                headers={"origin": "http://testserver"},
            )
            assert answer.status_code in (200, 202)
            return str(answer.json()["refresh"])

        # The first batch names the unpushed commit beside a pushed one: one query.
        assert ask(sample_oids=[OID_UNPUSHED, topic]) == "started"
        first = _wait_for_settle(client)
        assert first["attributions_by_oid"] == {topic: "octocat"}
        assert asked_github() == [f"gh api graphql contributor-commits oids={OID_UNPUSHED},{topic}"]

        # Asked for alone, at once: GitHub's answer is remembered, so no job and no query.
        assert ask(sample_oids=[OID_UNPUSHED]) == "not_due"
        assert ask(sample_oids=[OID_UNPUSHED], speculative=True) == "not_due"
        assert asked_github() == []

        # Asked for beside a commit that is due, the query names the due commit alone.
        assert ask(sample_oids=[OID_UNPUSHED, base]) == "started"
        second = _wait_for_settle(client)
        assert second["attributions_by_oid"] == {topic: "octocat", base: None}
        assert asked_github() == [f"gh api graphql contributor-commits oids={base}"]

        # A reader's retry asks whatever is remembered.
        assert ask(sample_oids=[OID_UNPUSHED], retry=True) == "started"
        _wait_for_settle(client)
        assert asked_github() == [f"gh api graphql contributor-commits oids={OID_UNPUSHED}"]

        # Pushed, the commit is still not asked for inside the window, and resolves after it.
        pushed = contributor_profiles_entries(
            commits={
                OID_UNPUSHED: {
                    "oid": OID_UNPUSHED,
                    "author": {
                        "email": "carol@example.com",
                        "name": "Carol",
                        "user": contributor_user_node("maintainer", name="Repo Maintainer"),
                    },
                }
            }
        )
        _gh(tmp_path, monkeypatch, pushed)
        _later(monkeypatch, ABSENT_COMMIT_FRESH_FOR_S - 1)
        assert ask(sample_oids=[OID_UNPUSHED]) == "not_due"
        assert asked_github() == []
        _later(monkeypatch, ABSENT_COMMIT_FRESH_FOR_S)
        assert ask(sample_oids=[OID_UNPUSHED]) == "started"
        resolved = _wait_for_settle(client)
        assert resolved["attributions_by_oid"][OID_UNPUSHED] == "maintainer"
        assert asked_github() == [f"gh api graphql contributor-commits oids={OID_UNPUSHED}"]


def test_repository_owner_handles_deleted_bot_and_org_without_aborting_batch(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gh(tmp_path, monkeypatch, contributor_profiles_entries())
    asyncio.run(
        refresh_contributors(
            repository,
            logins=("octocat", "deleted-ghost", "dependabot[bot]", "octo-org", "maintainer"),
        )
    )
    assert logged_gh_calls(tmp_path) == [
        "gh api user",
        "gh api graphql contributor-users logins=octocat,deleted-ghost,dependabot[bot],octo-org,maintainer",
    ]
    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    env = contributors_envelope(view)
    assert env["state"] == "current"
    assert sorted(env["profiles"]) == ["maintainer", "octocat"]

    # Negative-cache tombstones (payload_json == "") are persisted for deleted/bot/org handles:
    # immediate automatic refresh is not_due (0 gh calls) and tombstones never leak onto wire.
    assert not refresh_wanted(
        repository,
        ContributorsRefreshRequest(
            logins=("octocat", "deleted-ghost", "dependabot[bot]", "octo-org", "maintainer")
        ),
    )
    assert not refresh_wanted(
        repository,
        ContributorsRefreshRequest(logins=("dependabot[bot]",)),
    )
    assert contributors_envelope(view, login="dependabot[bot]")["profiles"] == {}
    asyncio.run(
        refresh_contributors(
            repository,
            logins=("octocat", "deleted-ghost", "dependabot[bot]", "octo-org", "maintainer"),
        )
    )
    assert logged_gh_calls(tmp_path) == []

    # retry=True and TTL expiry still re-probe negatively cached handles (and upgrade them if
    # GitHub later returns a User).
    assert refresh_wanted(
        repository,
        ContributorsRefreshRequest(logins=("dependabot[bot]",), retry=True),
    )
    _later(monkeypatch, CONTRIBUTOR_PROFILES_TTL_S + 5)
    assert refresh_wanted(
        repository,
        ContributorsRefreshRequest(logins=("deleted-ghost",)),
    )
    reborn = contributor_user_node("deleted-ghost", name="Reborn User")
    _gh(tmp_path, monkeypatch, contributor_profiles_entries(users={"deleted-ghost": reborn}))
    asyncio.run(refresh_contributors(repository, logins=("deleted-ghost",)))
    after_reborn = contributors_envelope(view)
    assert "deleted-ghost" in after_reborn["profiles"]
    assert after_reborn["profiles"]["deleted-ghost"]["name"] == "Reborn User"


def test_negative_cache_tombstone_only_repo_stays_absent_and_not_due(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gh(tmp_path, monkeypatch, contributor_profiles_entries())
    asyncio.run(refresh_contributors(repository, logins=("dependabot[bot]", "octo-org")))
    assert len(logged_gh_calls(tmp_path)) == 2

    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    env = contributors_envelope(view)
    assert env["state"] == "absent"
    assert env["reason"] == "not_cached"
    assert env["profiles"] == {}
    assert not refresh_wanted(
        repository, ContributorsRefreshRequest(logins=("dependabot[bot]", "octo-org"))
    )


# ── Reader isolation, account_changed, asked_repository, monotonic, clear ─────


def test_reader_isolation_and_private_failure_across_accounts(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    alice = contributor_user_node("octocat", name="Private Alice", followers=99)
    api_a = contributor_profiles_entries(
        reader=READER,
        commits={
            OID_ALICE: {
                "oid": OID_ALICE,
                "author": {"email": "alice@example.com", "name": "Alice", "user": alice},
            }
        },
        users={"octocat": alice},
    )
    _gh(tmp_path, monkeypatch, api_a, login=READER)
    asyncio.run(refresh_contributors(repository, sample_oids=(OID_ALICE,)))
    seed_catalog(
        repository,
        [
            {
                **head_item(7, "feat/private", "Private PR"),
                "user": {
                    "login": "octocat",
                    "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
                },
            }
        ],
        reader=READER,
        fetched_at=STAMP,
    )

    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    env_a = contributors_envelope(view)
    assert env_a["reader"] == f"gh:{READER}"
    assert env_a["profiles"]["octocat"]["followers"] == 99
    assert env_a["pulls_by_login"]["octocat"]["total"] == 1

    # Switch to Reader B lacking access -> Reader B must NOT see Reader A's profiles,
    # attributions, OR pulls!
    gh.forget_account()
    _gh(
        tmp_path,
        monkeypatch,
        {
            "graphql:contributor-commits": ok(
                "graphql:contributor-commits",
                {"data": {"viewer": {"login": ANOTHER_READER}, "repository": None}},
            )
        },
        login=ANOTHER_READER,
    )
    asyncio.run(refresh_contributors(repository, sample_oids=(OID_ALICE,), retry=True))

    env_b = contributors_envelope(view)
    assert env_b["state"] == "absent"
    assert env_b["reason"] == "not_found_or_private"
    assert env_b["reader"] is None
    assert env_b["attributions_by_oid"] == {}
    assert env_b["profiles"] == {}
    assert env_b["pulls_by_login"] == {}

    # Reader A's isolated rows remain intact on disk under reader=gh:octo-reader!
    snap_a = read_contributors_snapshot(repository, reader=f"gh:{READER}")
    assert "octocat" in snap_a.profiles and snap_a.attributions_by_oid == {OID_ALICE: "octocat"}

    # Reader B succeeds with distinct data -> B becomes latest; switching back to A updates A
    # and restores A as latest even under the exact same pinned clock!
    gh.forget_account()
    alice_b = contributor_user_node("octocat", name="Public Alice", followers=5)
    api_b = contributor_profiles_entries(
        reader=ANOTHER_READER,
        commits={
            OID_ALICE: {
                "oid": OID_ALICE,
                "author": {"email": "alice@example.com", "name": "Alice", "user": alice_b},
            }
        },
        users={"octocat": alice_b},
    )
    _gh(tmp_path, monkeypatch, api_b, login=ANOTHER_READER)
    asyncio.run(refresh_contributors(repository, sample_oids=(OID_ALICE,), retry=True))
    env_b_ok = contributors_envelope(view)
    assert env_b_ok["reader"] == f"gh:{ANOTHER_READER}"
    assert env_b_ok["profiles"]["octocat"]["followers"] == 5
    # Reader B still does NOT see Reader A's catalog pulls!
    assert env_b_ok["pulls_by_login"] == {}

    gh.forget_account()
    _gh(tmp_path, monkeypatch, api_a, login=READER)
    asyncio.run(refresh_contributors(repository, logins=("octocat",), retry=True))
    env_a_again = contributors_envelope(view)
    assert env_a_again["reader"] == f"gh:{READER}"
    assert env_a_again["profiles"]["octocat"]["followers"] == 99
    assert env_a_again["pulls_by_login"]["octocat"]["total"] == 1


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory permissions")
def test_unwritten_failure_on_ro_cache_isolates_readers_and_keeps_anonymous_fallback(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gh(tmp_path, monkeypatch, contributor_profiles_entries(), login=READER)
    asyncio.run(refresh_contributors(repository, logins=("octocat",)))
    LOCAL_SQLITE_POOL.close_all()

    pulls_dir = repository.home / source_pulls_directory(repository.slug)
    pulls_dir.chmod(0o500)
    try:
        gh.forget_account()
        _later(monkeypatch, 10)
        _gh(
            tmp_path,
            monkeypatch,
            {
                "graphql:contributor-users": ok(
                    "graphql:contributor-users",
                    {"data": {"viewer": {"login": ANOTHER_READER}, "repository": None}},
                )
            },
            login=ANOTHER_READER,
        )
        asyncio.run(refresh_contributors(repository, logins=("octocat",), retry=True))

        view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
        env = contributors_envelope(view)
        assert env["state"] == "absent"
        assert env["reason"] == "not_found_or_private"
        assert env["profiles"] == {}
        assert env["reader"] is None

        # Anonymous failure (reader=None) preserves last-known-good cached profiles as stale.
        contributors._UNWRITTEN.remember(  # pyright: ignore[reportPrivateUsage]
            repository,
            PullRefreshStamp(
                outcome="not_logged_in",
                message="signed out",
                at=utc_stamp(FETCHED_AT + timedelta(seconds=20)),
                reader=None,
            ),
        )
        anon = contributors_envelope(view)
        assert anon["state"] == "stale"
        assert "octocat" in anon["profiles"]
        assert anon["last_refresh"] is not None
        assert anon["last_refresh"]["outcome"] == "not_logged_in"
    finally:
        pulls_dir.chmod(0o700)


def test_account_changed_and_asked_repository_validation(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_catalog(
        repository,
        [head_item(1, "feat/id", "Keep repo id")],
        fetched_at=STAMP,
        repository_id="R_demo",
    )

    # 1. account_changed mid-query discards payload.
    _gh(tmp_path, monkeypatch, contributor_profiles_entries(reader=ANOTHER_READER), login=READER)
    asyncio.run(refresh_contributors(repository, logins=("octocat",)))
    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    env = contributors_envelope(view)
    assert env["profiles"] == {}
    assert env["last_refresh"] is not None and env["last_refresh"]["outcome"] == "account_changed"

    # 2. Renamed repo with same node ID succeeds.
    _gh(
        tmp_path,
        monkeypatch,
        contributor_profiles_entries(reader=READER, repository_id="R_demo"),
        login=READER,
    )
    asyncio.run(refresh_contributors(repository, logins=("octocat",), retry=True))
    good = contributors_envelope(view)
    assert good["state"] == "current" and "octocat" in good["profiles"]

    # 3. Reassigned repo with different node ID is rejected as unreadable without clobbering cache.
    _gh(
        tmp_path,
        monkeypatch,
        contributor_profiles_entries(
            reader=READER,
            repository_id="R_other",
            users={"octocat": contributor_user_node("octocat", followers=9999)},
        ),
        login=READER,
    )
    asyncio.run(refresh_contributors(repository, logins=("octocat",), retry=True))
    after = contributors_envelope(view)
    assert after["state"] == "stale"
    assert after["last_refresh"] is not None and after["last_refresh"]["outcome"] == "unreadable"
    assert after["profiles"]["octocat"]["followers"] == 42


def test_publish_contributors_enforces_monotonic_observed_at_and_active_rate_hold(
    repository: ListedRepository,
) -> None:
    reader = f"gh:{READER}"
    older_at = utc_stamp(FETCHED_AT)
    newer_at = utc_stamp(FETCHED_AT + timedelta(seconds=120))
    prof_new = parse_user_profile(contributor_user_node("octocat", followers=100))
    prof_old = parse_user_profile(contributor_user_node("octocat", followers=10))
    assert prof_new is not None and prof_old is not None

    assert publish_contributors(
        repository,
        reader=reader,
        attributions=[
            CommitAttributionWrite(
                oid=OID_ALICE,
                login="octocat",
                email_hash=hash_email("alice@example.com"),
                status="resolved",
                resolved_at=newer_at,
            )
        ],
        profiles=[(prof_new, compute_profile_revision(prof_new), newer_at)],
        stamp=PullRefreshStamp(outcome="succeeded", at=newer_at, reader=reader),
    )

    # Delayed older writer rejected cleanly without overwriting newer profile or resolved OID.
    assert (
        publish_contributors(
            repository,
            reader=reader,
            attributions=[
                CommitAttributionWrite(
                    oid=OID_ALICE,
                    login=None,
                    email_hash=hash_email("alice@example.com"),
                    status="unlinked",
                    resolved_at=older_at,
                )
            ],
            profiles=[(prof_old, compute_profile_revision(prof_old), older_at)],
            stamp=PullRefreshStamp(outcome="succeeded", at=older_at, reader=reader),
        )
        is False
    )
    snap = read_contributors_snapshot(repository)
    assert snap.profiles["octocat"][0].followers == 100
    assert snap.attributions_by_oid[OID_ALICE] == "octocat"

    # Active rate_limited hold commits even from older at without rewinding observed_at.
    active_hold = PullRefreshStamp(
        outcome="rate_limited",
        message="rate limited",
        at=older_at,
        reset_at=utc_stamp(FETCHED_AT + timedelta(hours=1)),
        reader=reader,
    )
    assert publish_contributors(
        repository, reader=reader, attributions=(), profiles=(), stamp=active_hold
    )
    # While active rate hold holds, a non-rate-limit write is refused.
    assert (
        publish_contributors(
            repository,
            reader=reader,
            attributions=(),
            profiles=[(prof_new, compute_profile_revision(prof_new), newer_at)],
            stamp=PullRefreshStamp(outcome="succeeded", at=newer_at, reader=reader),
        )
        is False
    )


def test_publish_contributors_concurrent_batch_and_targeted_click_preserve_disjoint_rows(
    repository: ListedRepository,
) -> None:
    reader = f"gh:{READER}"
    t0 = utc_stamp(FETCHED_AT)
    t1 = utc_stamp(FETCHED_AT + timedelta(seconds=1))
    t2 = utc_stamp(FETCHED_AT + timedelta(seconds=2))
    prof_maintainer_new = parse_user_profile(contributor_user_node("maintainer", followers=25))
    prof_maintainer_old = parse_user_profile(contributor_user_node("maintainer", followers=5))
    prof_octocat = parse_user_profile(contributor_user_node("octocat", followers=42))
    assert (
        prof_maintainer_new is not None
        and prof_maintainer_old is not None
        and prof_octocat is not None
    )

    # Fast targeted single-profile click commits at T+1s first.
    assert publish_contributors(
        repository,
        reader=reader,
        attributions=(),
        profiles=[(prof_maintainer_new, compute_profile_revision(prof_maintainer_new), t1)],
        stamp=PullRefreshStamp(outcome="succeeded", at=t1, reader=reader),
    )

    # Concurrent batch job from T commits disjoint OID_ALICE + octocat AND an older maintainer:
    # disjoint rows commit, per-row guard keeps newer maintainer, repo_ops stays at T+1s.
    assert publish_contributors(
        repository,
        reader=reader,
        attributions=[
            CommitAttributionWrite(
                oid=OID_ALICE,
                login="octocat",
                email_hash=hash_email("alice@example.com"),
                status="resolved",
                resolved_at=t0,
            )
        ],
        profiles=[
            (prof_octocat, compute_profile_revision(prof_octocat), t0),
            (prof_maintainer_old, compute_profile_revision(prof_maintainer_old), t0),
        ],
        stamp=PullRefreshStamp(outcome="succeeded", at=t0, reader=reader),
    )
    snap = read_contributors_snapshot(repository)
    assert snap.attributions_by_oid == {OID_ALICE: "octocat"}
    assert snap.profiles["octocat"][0].followers == 42
    assert snap.profiles["maintainer"][0].followers == 25
    assert snap.durable_stamp is not None and snap.durable_stamp.at == t1

    # A failing targeted click at T+2s does not discard a concurrent batch commit from T+1s.
    assert publish_contributors(
        repository,
        reader=reader,
        attributions=(),
        profiles=(),
        stamp=PullRefreshStamp(outcome="network_error", message="offline", at=t2, reader=reader),
    )
    assert publish_contributors(
        repository,
        reader=reader,
        attributions=[
            CommitAttributionWrite(
                oid=OID_ALICE_2,
                login="octocat",
                email_hash=hash_email("alice@example.com"),
                status="resolved",
                resolved_at=t1,
            )
        ],
        profiles=(),
        stamp=PullRefreshStamp(outcome="succeeded", at=t1, reader=reader),
    )
    after_fail = read_contributors_snapshot(repository)
    assert after_fail.attributions_by_oid[OID_ALICE_2] == "octocat"
    assert after_fail.durable_stamp is not None
    assert after_fail.durable_stamp.outcome == "network_error"
    assert after_fail.durable_stamp.at == t2


def test_bare_rate_hold_blocks_concurrent_authenticated_writes_and_is_never_shadowed(
    repository: ListedRepository,
) -> None:
    reader_a = f"gh:{READER}"
    reader_b = f"gh:{ANOTHER_READER}"
    t0 = utc_stamp(FETCHED_AT)
    t1 = utc_stamp(FETCHED_AT + timedelta(seconds=1))
    t10 = utc_stamp(FETCHED_AT + timedelta(seconds=10))
    t20 = utc_stamp(FETCHED_AT + timedelta(seconds=20))
    reset_1h = utc_stamp(FETCHED_AT + timedelta(hours=1))
    reset_30m = utc_stamp(FETCHED_AT + timedelta(minutes=30))
    prof = parse_user_profile(contributor_user_node("octocat", followers=42))
    assert prof is not None

    # 1. Authenticated op at T+10s, then bare reader=None rate hold from T:
    # bare hold anchors observed_at >= T+10s and is never shadowed by T+10s!
    assert publish_contributors(
        repository,
        reader=reader_a,
        attributions=(),
        profiles=[(prof, compute_profile_revision(prof), t10)],
        stamp=PullRefreshStamp(outcome="succeeded", at=t10, reader=reader_a),
    )
    bare_hold = PullRefreshStamp(
        outcome="rate_limited",
        message="rate limited before account check",
        at=t0,
        reset_at=reset_1h,
        reader=None,
    )
    assert publish_contributors(
        repository, reader=None, attributions=(), profiles=(), stamp=bare_hold
    )
    assert contributors._rate_hold(repository) is not None  # pyright: ignore[reportPrivateUsage]
    assert not refresh_wanted(repository, ContributorsRefreshRequest(logins=("maintainer",)))
    assert not refresh_wanted(
        repository, ContributorsRefreshRequest(logins=("maintainer",), retry=True)
    )

    # 2. Concurrent authenticated write at T+20s (same reader OR another reader) is REFUSED!
    for writer_reader in (reader_a, reader_b):
        assert (
            publish_contributors(
                repository,
                reader=writer_reader,
                attributions=(),
                profiles=[(prof, compute_profile_revision(prof), t20)],
                stamp=PullRefreshStamp(outcome="succeeded", at=t20, reader=writer_reader),
            )
            is False
        )
    # 3. A delayed rate_limited write with a shorter reset_at on the same bare key cannot shorten it.
    shorter_hold = PullRefreshStamp(
        outcome="rate_limited",
        message="earlier hold",
        at=t1,
        reset_at=reset_30m,
        reader=None,
    )
    assert (
        publish_contributors(
            repository, reader=None, attributions=(), profiles=(), stamp=shorter_hold
        )
        is False
    )
    held = contributors._rate_hold(repository)  # pyright: ignore[reportPrivateUsage]
    assert held is not None and held.reset_at == reset_1h

    # Envelope still exposes the active rate hold and retains last-known-good cached profiles.
    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    env = contributors_envelope(view)
    assert env["state"] == "stale"
    assert "octocat" in env["profiles"]
    assert env["last_refresh"] is not None and env["last_refresh"]["outcome"] == "rate_limited"


def test_cached_profile_strips_unsafe_website_and_html_urls_on_read(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gh(tmp_path, monkeypatch, contributor_profiles_entries())
    asyncio.run(refresh_contributors(repository, logins=("octocat",)))
    LOCAL_SQLITE_POOL.close_all()

    # Tamper SQLite row directly with unsafe URLs across every URL column.
    with contextlib.closing(sqlite3.connect(_catalog_path(repository))) as db:
        row = db.execute(
            "SELECT payload_json FROM contributor_profiles WHERE login = 'octocat'"
        ).fetchone()
        assert row is not None
        poisoned = json.loads(row[0])
        poisoned["avatar_url"] = "https://evil.invalid/u/1"
        poisoned["avatar_url_large"] = "http://avatars.githubusercontent.com/u/1"
        poisoned["website_url"] = "javascript:alert(1)"
        poisoned["html_url"] = "data:text/html,<script>alert(2)</script>"
        db.execute(
            "UPDATE contributor_profiles SET payload_json = ? WHERE login = 'octocat'",
            (json.dumps(poisoned),),
        )
        db.commit()

    # Direct Pydantic cache-read validation AND full HTTP envelope strip every unsafe URL.
    validated = ContributorProfile.model_validate(poisoned)
    assert validated.avatar_url is None
    assert validated.avatar_url_large is None
    assert validated.website_url is None
    assert validated.html_url is None

    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    env = contributors_envelope(view)
    assert "octocat" in env["profiles"]
    prof = env["profiles"]["octocat"]
    assert prof["avatar_url"] is None
    assert prof["avatar_url_large"] is None
    assert prof["website_url"] is None
    assert prof["html_url"] is None


def test_rate_hold_and_gh_budget_lanes_and_speculative_share(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Core catalog rate limit holds automatic, speculative, retry, AND targeted clicks!
    held = PullRefreshStamp(
        outcome="rate_limited",
        at=utc_stamp(FETCHED_AT),
        reset_at=utc_stamp(FETCHED_AT + timedelta(hours=1)),
    )
    pull_list.write_list_refresh(repository.home, repository.slug, "all", held)
    assert not refresh_wanted(repository, ContributorsRefreshRequest(sample_oids=(OID_ALICE,)))
    assert not refresh_wanted(
        repository, ContributorsRefreshRequest(sample_oids=(OID_ALICE,), retry=True)
    )
    assert not refresh_wanted(
        repository, ContributorsRefreshRequest(logins=("octocat",), selected=True)
    )

    # Once hold expires, below GraphQL BACKGROUND_FLOOR blocks automatic & speculative,
    # while explicit retry AND targeted single-profile click bypass the floor!
    _later(monkeypatch, 3601)
    gh_budget.observe(
        {
            "x-ratelimit-limit": "5000",
            "x-ratelimit-remaining": "100",
            "x-ratelimit-reset": str(int((FETCHED_AT + timedelta(hours=2)).timestamp())),
            "x-ratelimit-resource": "graphql",
        },
        resource="graphql",
    )
    assert not refresh_wanted(repository, ContributorsRefreshRequest(sample_oids=(OID_ALICE,)))
    assert not refresh_wanted(
        repository, ContributorsRefreshRequest(sample_oids=(OID_ALICE,), speculative=True)
    )
    assert refresh_wanted(
        repository, ContributorsRefreshRequest(sample_oids=(OID_ALICE,), retry=True)
    )
    assert refresh_wanted(
        repository, ContributorsRefreshRequest(logins=("octocat",), selected=True)
    )
    # A view's batch that holds one login and no commit is still an automatic ask: only
    # the request saying a reader selected the contributor passes the floor.
    assert not refresh_wanted(repository, ContributorsRefreshRequest(logins=("octocat",)))

    # Above floor, exhausting SPECULATIVE_GRAPHQL_PER_HOUR blocks speculative=True while admitting
    # visible automatic batch (speculative=False)!
    gh_budget.forget()
    now_t = FETCHED_AT + timedelta(seconds=3601)
    with gh_budget.speculative():
        gh_budget.spent(gh_budget.SPECULATIVE_GRAPHQL_PER_HOUR, now=now_t, resource="graphql")
    assert not refresh_wanted(
        repository, ContributorsRefreshRequest(sample_oids=(OID_ALICE,), speculative=True)
    )
    assert refresh_wanted(
        repository, ContributorsRefreshRequest(sample_oids=(OID_ALICE,), speculative=False)
    )


def test_clear_pulls_wipes_contributor_tables_and_unwritten_cache(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gh(tmp_path, monkeypatch, contributor_profiles_entries())
    asyncio.run(refresh_contributors(repository, logins=("octocat",)))
    contributors._UNWRITTEN.remember(  # pyright: ignore[reportPrivateUsage]
        repository,
        PullRefreshStamp(outcome="cache_unwritable", message="blocked", at=STAMP),
    )

    cleared = clear_pulls(repository.home, repository.slug)
    assert cleared >= 1
    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    env = contributors_envelope(view)
    assert env["state"] == "absent"
    assert env["reason"] == "not_cached"
    assert env["profiles"] == {}
    assert contributors.last_refresh(repository.home, repository.source) is None


# ── SQLite pulls join, EXPLAIN QUERY PLAN, recent_pulls, readiness ───────────


def test_sqlite_pulls_join_uses_pulls_author_number_index_and_attaches_readiness(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [
        {
            **head_item(10, "feat/open", "Open PR", state="open"),
            "user": {
                "login": "OctoCat",
                "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
            },
            "head": {"ref": "feat/open", "sha": "a" * 40, "repo": {"full_name": "octo/demo"}},
            "base": {"ref": "topic", "sha": "1" * 40},
        },
        {
            **head_item(9, "feat/draft", "Draft PR", state="open", draft=True),
            "user": {
                "login": "octocat",
                "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
            },
            "head": {"ref": "feat/draft", "sha": "b" * 40, "repo": {"full_name": "octo/demo"}},
            "base": {"ref": "topic", "sha": "1" * 40},
        },
        {
            **head_item(8, "fix/merged", "Merged PR", state="closed", merged=True),
            "user": {
                "login": "octocat",
                "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
            },
        },
        {
            **head_item(7, "fix/closed", "Closed PR", state="closed", merged=False),
            "user": {
                "login": "octocat",
                "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
            },
        },
        {
            **head_item(6, "feat/other", "Other author PR", state="open"),
            "user": {
                "login": "maintainer",
                "avatar_url": "https://avatars.githubusercontent.com/u/2?v=4",
            },
        },
    ]
    seed_catalog(repository, items, reader=READER, fetched_at=STAMP)
    # Write cached operational status for pull request 10 (matching head & base) and 9 (stale head).
    assert write_pull_status(
        repository,
        PullStatus(
            number=10,
            head="a" * 40,
            base_ref="topic",
            observed_at=STAMP,
            observed_by="read",
            conflicts="mergeable",
            merge_state="clean",
            review_decision="approved",
            checks=ChecksSummary(
                state="success", counts={bucket: int(bucket == "pass") for bucket in BUCKETS}
            ),
        ),
    )
    assert write_pull_status(
        repository,
        PullStatus(
            number=9,
            head="f" * 40,  # does not match row.head_oid ("b" * 40)
            base_ref="topic",
            observed_at=STAMP,
            observed_by="read",
            conflicts="mergeable",
            merge_state="clean",
            review_decision="approved",
            checks=ChecksSummary(
                state="success", counts={bucket: int(bucket == "pass") for bucket in BUCKETS}
            ),
        ),
    )
    write_scan_stamp(
        repository.home,
        repository.slug,
        ScanStamp(
            outcome="succeeded",
            at=STAMP,
            started_at=STAMP,
            next_at=STAMP,
            reader=f"gh:{READER}",
            trigger="changed",
            pages=1,
            rows=2,
            cost=1,
            unknown=0,
            walked_at=STAMP,
            walked_numbers=(10, 9),
        ),
    )
    _gh(tmp_path, monkeypatch, contributor_profiles_entries())
    asyncio.run(refresh_contributors(repository, logins=("octocat",)))

    # Assert SQLite EXPLAIN QUERY PLAN uses pulls_author_number and commit_attributions_reader_login!
    LOCAL_SQLITE_POOL.close_all()
    with contextlib.closing(sqlite3.connect(_catalog_path(repository))) as db:
        plan_counts = " ".join(
            str(r[3])
            for r in db.execute(
                "EXPLAIN QUERY PLAN SELECT MIN(author), COUNT(*), "
                "SUM(CASE WHEN state = 'open' THEN 1 ELSE 0 END) "
                "FROM pulls WHERE author COLLATE NOCASE IN (?) GROUP BY author COLLATE NOCASE",
                ("octocat",),
            ).fetchall()
        )
        assert "USING INDEX pulls_author_number" in plan_counts
        plan_recent = " ".join(
            str(r[3])
            for r in db.execute(
                "EXPLAIN QUERY PLAN SELECT number, body FROM pulls "
                "WHERE author = ? COLLATE NOCASE ORDER BY number DESC LIMIT ?",
                ("octocat", 10),
            ).fetchall()
        )
        assert "USING INDEX pulls_author_number" in plan_recent
        plan_attrs = " ".join(
            str(r[3])
            for r in db.execute(
                "EXPLAIN QUERY PLAN SELECT oid, login FROM commit_attributions "
                "WHERE reader = ? AND login = ? COLLATE NOCASE AND source = ?",
                (f"gh:{READER}", "octocat", repository.source),
            ).fetchall()
        )
        assert "USING INDEX commit_attributions_reader_login" in plan_attrs

    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    summary = contributors_envelope(view)
    assert summary["pulls_limited"] is False
    assert summary["recent_pulls"] == []
    assert summary["pulls_by_login"]["octocat"] == {
        "open": 2,
        "merged": 1,
        "closed": 1,
        "total": 4,
        "reviews": None,
    }
    assert summary["pulls_by_login"]["maintainer"] == {
        "open": 1,
        "merged": 0,
        "closed": 0,
        "total": 1,
        "reviews": None,
    }

    # Targeted ?login=OCTOCAT (case-insensitive!) returns recent_pulls with cached readiness.
    targeted = contributors_envelope(view, login="OCTOCAT", recent_limit=3)
    assert list(targeted["pulls_by_login"]) == ["octocat"]
    assert [p["number"] for p in targeted["recent_pulls"]] == [10, 9, 8]
    pull_open, pull_draft, pull_merged = targeted["recent_pulls"]
    assert pull_open["state"] == "open" and pull_open["href"] == "/pull/10"
    assert pull_open["readiness"] is not None and pull_open["readiness"]["verdict"] == "ready"
    assert pull_draft["state"] == "draft" and pull_draft["readiness"] is None  # mismatched head
    assert (
        pull_merged["state"] == "merged" and pull_merged["readiness"] is None
    )  # merged has no readiness

    # Verify pulls_limited reports True honestly when cached PR count exceeds scan bound.
    monkeypatch.setattr(contributors, "_CONTRIBUTOR_PULLS_SCAN_ROWS", 2)
    limited = contributors_envelope(view)
    assert limited["pulls_limited"] is True


def test_unscoped_pulls_scan_uses_primary_key_limit_stays_bounded_and_degrades_gracefully(
    repository: ListedRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Seed a valid v8 catalog with cached profile + attribution, then bulk-insert 80,000 PRs
    # (> _CONTRIBUTOR_PULLS_SCAN_ROWS = 50_000) to prove O(_CONTRIBUTOR_PULLS_SCAN_ROWS) scaling.
    seed_catalog(
        repository, [head_item(1, "feat/seed", "Seed PR")], reader=READER, fetched_at=STAMP
    )
    alice = contributor_user_node("octocat", name="The Octocat")
    _gh(
        tmp_path,
        monkeypatch,
        contributor_profiles_entries(
            commits={
                OID_ALICE: {
                    "oid": OID_ALICE,
                    "author": {"email": "alice@example.com", "user": alice},
                }
            }
        ),
    )
    asyncio.run(refresh_contributors(repository, sample_oids=(OID_ALICE,)))
    LOCAL_SQLITE_POOL.close_all()

    total_rows = 80_000
    with contextlib.closing(sqlite3.connect(_catalog_path(repository))) as db:
        db.execute("DELETE FROM pulls")
        db.executemany(
            "INSERT INTO pulls("
            "number, state, updated_at, body, title, author, head_repository, head_ref, draft, merged_at"
            ") VALUES(?, ?, ?, '{}', '', ?, '', '', 0, ?)",
            [
                (
                    i,
                    "open" if i % 2 == 0 else "closed",
                    STAMP,
                    f"user-{i % 100}" if i > 30_000 else "ancient-author",
                    STAMP if i % 4 == 1 else None,
                )
                for i in range(1, total_rows + 1)
            ],
        )
        raw_cp = db.execute("SELECT value FROM checkpoint WHERE id = 1").fetchone()[0]
        cp = json.loads(raw_cp)
        cp["cached"] = {"all": total_rows, "open": total_rows // 2, "closed": total_rows // 2}
        db.execute("UPDATE checkpoint SET value = ? WHERE id = 1", (json.dumps(cp),))
        db.commit()

        # Verify EXPLAIN QUERY PLAN uses direct reverse PK scan (no full index scan, no temp B-tree).
        sql = "SELECT author, state, merged_at IS NOT NULL FROM pulls ORDER BY number DESC LIMIT ?"
        plan = [str(r[3]) for r in db.execute(f"EXPLAIN QUERY PLAN {sql}", (50_000,)).fetchall()]
        assert plan == ["SCAN pulls"]
        assert not any("pulls_author_number" in step or "TEMP B-TREE" in step for step in plan)

        # Verify opcode count stays well below _CONTRIBUTOR_READ_OPCODES (2_000_000).
        ticks = 0

        def _tick() -> int:
            nonlocal ticks
            ticks += 1
            return 0

        db.set_progress_handler(_tick, 1000)
        db.execute(sql, (50_000,)).fetchall()
        db.set_progress_handler(None, 0)
        assert ticks * 1000 < 1_000_000

    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    env = contributors_envelope(view)
    assert env["state"] == "current"
    assert env["pulls_limited"] is True
    assert env["attributions_by_oid"] == {OID_ALICE: "octocat"}
    assert "octocat" in env["profiles"]
    assert "ancient-author" not in env["pulls_by_login"]
    assert sum(int(v["total"] or 0) for v in env["pulls_by_login"].values()) == 50_000

    # Even if the pulls query is interrupted by read_opcodes, cached profiles & attributions survive!
    monkeypatch.setattr(contributors, "_CONTRIBUTOR_READ_OPCODES", 50_000)
    degraded = contributors_envelope(view)
    assert degraded["state"] == "current"
    assert degraded["attributions_by_oid"] == {OID_ALICE: "octocat"}
    assert "octocat" in degraded["profiles"]
    assert degraded["pulls_by_login"] == {}
    assert degraded["pulls_limited"] is True


def test_mixed_case_pulls_author_fallback_is_deterministic_across_scoped_and_unscoped(
    repository: ListedRepository,
) -> None:
    items = [
        {
            **head_item(3, "feat/c", "PR C"),
            "user": {
                "login": "octocat",
                "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
            },
        },
        {
            **head_item(2, "feat/b", "PR B"),
            "user": {
                "login": "OctoCat",
                "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
            },
        },
        {
            **head_item(1, "feat/a", "PR A"),
            "user": {
                "login": "octoCat",
                "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
            },
        },
    ]
    seed_catalog(repository, items, reader=READER, fetched_at=STAMP)
    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)

    # Without profile or attribution, both unscoped and scoped fall back deterministically to MIN(author).
    unscoped = contributors_envelope(view)
    scoped = contributors_envelope(view, login="OCTOCAT")
    assert list(unscoped["pulls_by_login"]) == ["OctoCat"]
    assert list(scoped["pulls_by_login"]) == ["OctoCat"]
    assert unscoped["pulls_by_login"]["OctoCat"]["total"] == 3
    assert scoped["pulls_by_login"]["OctoCat"]["total"] == 3

    # With a resolved commit attribution, canonical_case adopts attribution casing.
    reader = f"gh:{READER}"
    assert publish_contributors(
        repository,
        reader=reader,
        attributions=[
            CommitAttributionWrite(
                oid=OID_ALICE,
                login="octoCat",
                email_hash=hash_email("alice@example.com"),
                status="resolved",
                resolved_at=STAMP,
            )
        ],
        profiles=(),
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=reader),
    )
    assert list(contributors_envelope(view)["pulls_by_login"]) == ["octoCat"]
    assert list(contributors_envelope(view, login="OCTOCAT")["pulls_by_login"]) == ["octoCat"]

    # Once a profile is cached, canonical profile casing wins.
    prof = parse_user_profile(contributor_user_node("octocat"))
    assert prof is not None
    assert publish_contributors(
        repository,
        reader=reader,
        attributions=(),
        profiles=[(prof, compute_profile_revision(prof), STAMP)],
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=reader),
    )
    assert list(contributors_envelope(view)["pulls_by_login"]) == ["octocat"]
    assert list(contributors_envelope(view, login="OCTOCAT")["pulls_by_login"]) == ["octocat"]


# ── HTTP routes: validation, >1024B SHA-256 POST, ETag/304, concurrency ──────


def test_non_github_folder_returns_not_github_and_409_on_refresh(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "README.md").write_text("# Plain\n", encoding="utf-8")

    with _serving(plain) as client:
        got = client.get(CONTRIBUTORS_ROUTE)
        assert got.status_code == 200
        assert got.headers.get("cache-control") == "no-store"
        body = got.json()
        assert body["state"] == "not_github"
        assert body["reason"] == "not_github"
        assert body["freshness"] == "absent"
        assert body["profiles"] == {}
        assert body["pulls_by_login"] == {}
        assert body["recent_pulls"] == []

        # Strict query validation rejects unknown params & malformed login / recent_limit.
        assert client.get(f"{CONTRIBUTORS_ROUTE}?extra=1").status_code == 400
        assert client.get(f"{CONTRIBUTORS_ROUTE}?login=bad/login").status_code == 400
        assert client.get(f"{CONTRIBUTORS_ROUTE}?login=ok&recent_limit=abc").status_code == 400
        assert client.get(f"{CONTRIBUTORS_ROUTE}?login=a&login=b").status_code == 400

        post = client.post(
            "/api/plugin/github/contributors-refresh",
            json={"logins": ["octocat"]},
            headers={"origin": "http://testserver"},
        )
        assert post.status_code == 409
        assert post.json()["code"] == "not_github"


def test_routes_post_sha256_batch_over_1024_bytes_etag_304_and_unchanged_revision(
    pull_origin: Origin, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)

    # 20 SHA-256 (64-hex) OIDs + 20 logins -> JSON body well over 1024 bytes!
    sha256_oids = [f"{i:064x}" for i in range(1, 21)]
    logins = [f"user-{i:02d}" for i in range(1, 21)]
    payload_dict: dict[str, Any] = {
        "sample_oids": sha256_oids,
        "logins": logins,
        "retry": False,
        "speculative": False,
    }
    raw_body_bytes = json.dumps(payload_dict).encode("utf-8")
    assert 1024 < len(raw_body_bytes) < MAX_CONTRIBUTORS_REFRESH_REQUEST_BYTES

    alice = contributor_user_node("octocat", name="The Octocat")
    commits = {
        oid: {
            "oid": oid,
            "author": {"email": "alice@example.com", "name": "Alice", "user": alice},
        }
        for oid in sha256_oids
    }
    users = {"octocat": alice, **{handle: contributor_user_node(handle) for handle in logins}}
    _gh(tmp_path, monkeypatch, contributor_profiles_entries(commits=commits, users=users))

    with _serving(checkout) as client:
        # Strict POST validation cases.
        for bad_body in (
            {"unknown": True},
            {"retry": "yes"},
            {"speculative": 1},
            {"selected": "yes"},
            # A reader selects one contributor: one login, no commit, never speculative.
            {"selected": True},
            {"selected": True, "logins": ["octocat", "maintainer"]},
            {"selected": True, "logins": ["octocat"], "sample_oids": [sha256_oids[0]]},
            {"selected": True, "logins": ["octocat"], "speculative": True},
            {"sample_oids": "not-a-list"},
            {"sample_oids": ["short"]},
            {"logins": ["bad/name"]},
        ):
            res = client.post(
                "/api/plugin/github/contributors-refresh",
                json=bad_body,
                headers={"origin": "http://testserver"},
            )
            assert res.status_code == 400 and res.json()["code"] == "invalid_request"

        # Oversized body (> 4096 bytes) rejected with 413.
        too_big = client.post(
            "/api/plugin/github/contributors-refresh",
            content=b'{"logins":["' + (b"a" * 5000) + b'"]}',
            headers={"origin": "http://testserver", "content-type": "application/json"},
        )
        assert too_big.status_code == 413

        # Empty targets -> 200 not_due with 0 gh calls.
        empty_res = client.post(
            "/api/plugin/github/contributors-refresh",
            json={},
            headers={"origin": "http://testserver"},
        )
        assert empty_res.status_code == 200
        assert empty_res.json()["refresh"] == "not_due"
        assert logged_gh_calls(tmp_path) == []

        # Offline GET before refresh returns absent with 0 gh calls.
        absent = client.get(CONTRIBUTORS_ROUTE)
        assert absent.status_code == 200
        assert absent.json()["state"] == "absent"
        assert absent.json()["reason"] == "not_cached"
        assert logged_gh_calls(tmp_path) == []

        # POST 20 SHA-256 OIDs + 20 logins (> 1024 B) succeeds -> 202 started!
        started = client.post(
            "/api/plugin/github/contributors-refresh",
            json=payload_dict,
            headers={"origin": "http://testserver"},
        )
        assert started.status_code == 202
        assert started.json()["refresh"] == "started"
        assert started.json()["status_route"] == CONTRIBUTORS_ROUTE

        settled = _wait_for_settle(client)
        assert settled["state"] == "current"
        assert len(settled["attributions_by_oid"]) == 20
        assert len(settled["profiles"]) == 21  # octocat + 20 logins

        first_get = client.get(CONTRIBUTORS_ROUTE)
        assert first_get.status_code == 200
        etag = first_get.headers["etag"]
        rev1 = first_get.json()["revision"]
        assert rev1 and len(rev1) == 64

        # Matching If-None-Match returns 304 while fresh.
        _later(monkeypatch, 600)
        not_mod = client.get(CONTRIBUTORS_ROUTE, headers={"If-None-Match": etag})
        assert not_mod.status_code == 304
        assert not_mod.headers["etag"] == etag

        # Repeat POST while fresh returns 200 not_due with 0 GraphQL points and ONE snapshot read!
        _ = logged_gh_calls(tmp_path)
        snapshot_reads = 0
        real_read_snapshot = contributors.read_contributors_snapshot

        def _counting_read_snapshot(*args: Any, **kwargs: Any) -> Any:
            nonlocal snapshot_reads
            snapshot_reads += 1
            return real_read_snapshot(*args, **kwargs)

        monkeypatch.setattr(contributors, "read_contributors_snapshot", _counting_read_snapshot)
        try:
            not_due = client.post(
                "/api/plugin/github/contributors-refresh",
                json=payload_dict,
                headers={"origin": "http://testserver"},
            )
        finally:
            monkeypatch.setattr(contributors, "read_contributors_snapshot", real_read_snapshot)
        assert not_due.status_code == 200
        assert not_due.json()["refresh"] == "not_due"
        assert snapshot_reads == 1
        assert logged_gh_calls(tmp_path) == []

        # Advance past CONTRIBUTOR_PROFILES_TTL_S -> stale flips to True, ETag changes,
        # revision stays IDENTICAL!
        _later(monkeypatch, CONTRIBUTOR_PROFILES_TTL_S + 5)
        stale_res = client.get(CONTRIBUTORS_ROUTE, headers={"If-None-Match": etag})
        assert stale_res.status_code == 200
        assert stale_res.headers["etag"] != etag
        stale_body = stale_res.json()
        assert stale_body["state"] == "stale"
        assert stale_body["profiles"]["octocat"]["stale"] is True
        assert stale_body["revision"] == rev1

        # Re-refresh after TTL with unchanged profile data updates fetched_at and preserves revision!
        re_started = client.post(
            "/api/plugin/github/contributors-refresh",
            json={"logins": ["octocat", *logins[:19]]},
            headers={"origin": "http://testserver"},
        )
        assert re_started.status_code == 202
        _wait_for_settle(client)
        # Also refresh the 20th login so all profiles are fresh again.
        re_last = client.post(
            "/api/plugin/github/contributors-refresh",
            json={"logins": [logins[19]]},
            headers={"origin": "http://testserver"},
        )
        assert re_last.status_code == 202
        refreshed = _wait_for_settle(client)
        assert refreshed["state"] == "current"
        assert refreshed["revision"] == rev1
        assert (
            refreshed["profiles"]["octocat"]["fetched_at"]
            != settled["profiles"]["octocat"]["fetched_at"]
        )
        assert refreshed["profiles"]["octocat"]["stale"] is False


def test_targeted_single_profile_click_uses_dedicated_key_and_readers_own_budget(
    pull_origin: Origin, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)

    # Record lane & budget for every gh_graphql call made during the test!
    observed: list[tuple[str, str, str]] = []
    real_graphql = contributors.gh_graphql

    async def spy_graphql(query: str, variables: Any, **kwargs: Any) -> dict[str, Any]:
        kind = "commits" if "ContributorCommitProfiles" in query else "users"
        observed.append((kind, gh_budget.current_budget(), gh_lanes.current_lane()))
        return await real_graphql(query, variables, **kwargs)

    monkeypatch.setattr(contributors, "gh_graphql", spy_graphql)
    _gh(
        tmp_path,
        monkeypatch,
        contributor_profiles_entries(pull_origin),
        latency_ms=[["graphql:contributor-commits", 180]],
    )

    with _serving(checkout) as client:
        # Start a slow speculative background batch job.
        batch_1 = client.post(
            "/api/plugin/github/contributors-refresh",
            json={"sample_oids": [pull_origin["topic"]], "speculative": True},
            headers={"origin": "http://testserver"},
        )
        assert batch_1.status_code == 202 and batch_1.json()["refresh"] == "started"

        # A second batch POST joins the running batch job.
        batch_2 = client.post(
            "/api/plugin/github/contributors-refresh",
            json={"sample_oids": [pull_origin["base"]]},
            headers={"origin": "http://testserver"},
        )
        assert batch_2.status_code == 202 and batch_2.json()["refresh"] == "joined"
        # An ask that joins is shown the job it joined, which a page follows to its end
        # before it sends an ask that job dropped again (`github-contributors` in
        # static/plugin-sdk-views.js).
        assert batch_2.json()["contributors"]["refreshing"] is True

        # So does a batch of one login and no commit: its shape does not make it a click.
        batch_3 = client.post(
            "/api/plugin/github/contributors-refresh",
            json={"logins": ["maintainer"]},
            headers={"origin": "http://testserver"},
        )
        assert batch_3.status_code == 202 and batch_3.json()["refresh"] == "joined"
        assert batch_3.json()["contributors"]["refreshing"] is True

        # Meanwhile, an explicit targeted single-profile click uses its OWN coordinator key
        # (does NOT join or starve behind the background batch) and runs as readers_own/visible!
        click = client.post(
            "/api/plugin/github/contributors-refresh",
            json={"logins": ["maintainer"], "selected": True},
            headers={"origin": "http://testserver"},
        )
        assert click.status_code == 202 and click.json()["refresh"] == "started"

        settled = _wait_for_settle(client)
        assert "maintainer" in settled["profiles"]
        assert "octocat" in settled["profiles"]

    assert ("commits", "speculative", "background") in observed
    assert ("users", "reader", "visible") in observed
    assert contributors_job_key(CANONICAL) == f"{CANONICAL}:contributors"
    assert (
        contributors_login_job_key(CANONICAL, "Maintainer")
        == f"{CANONICAL}:contributors:login:maintainer"
    )


def test_targeted_login_jobs_are_bounded_and_cleaned_up_on_completion_and_forget(
    pull_origin: Origin, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)

    handles = [f"dev-{i:02d}" for i in range(MAX_CONTRIBUTOR_LOGIN_JOBS + 2)]
    users = {handle: contributor_user_node(handle) for handle in handles}
    _gh(
        tmp_path,
        monkeypatch,
        contributor_profiles_entries(pull_origin, users=users),
        latency_ms=[["graphql:contributor-users", 250]],
    )

    with _serving(checkout) as client:
        # Start MAX_CONTRIBUTOR_LOGIN_JOBS concurrent targeted single-login jobs.
        for handle in handles[:MAX_CONTRIBUTOR_LOGIN_JOBS]:
            res = client.post(
                "/api/plugin/github/contributors-refresh",
                json={"logins": [handle], "selected": True},
                headers={"origin": "http://testserver"},
            )
            assert res.status_code == 202 and res.json()["refresh"] == "started"

        # Re-requesting an already-running login still joins (202).
        joined = client.post(
            "/api/plugin/github/contributors-refresh",
            json={"logins": [handles[0]], "selected": True},
            headers={"origin": "http://testserver"},
        )
        assert joined.status_code == 202 and joined.json()["refresh"] == "joined"
        assert joined.json()["contributors"]["refreshing"] is True

        # Another distinct targeted login past MAX_CONTRIBUTOR_LOGIN_JOBS is refused with 429 too_many.
        refused = client.post(
            "/api/plugin/github/contributors-refresh",
            json={"logins": [handles[MAX_CONTRIBUTOR_LOGIN_JOBS]], "selected": True},
            headers={"origin": "http://testserver"},
        )
        assert refused.status_code == 429
        assert refused.json()["refresh"] == "too_many"
        assert refused.json()["code"] == "too_many"

        # Poll ONLY scoped ?login=... routes (never unscoped GET!) so _ACTIVE_LOGIN_KEYS must be
        # cleaned up by task done callbacks rather than lazy unscoped polling.
        for handle in handles[:MAX_CONTRIBUTOR_LOGIN_JOBS]:
            _wait_for_settle(client, route=f"{CONTRIBUTORS_ROUTE}?login={handle}")

        tracked = contributors._ACTIVE_LOGIN_KEYS  # pyright: ignore[reportPrivateUsage]
        assert all(not by_src for by_src in tracked.values())

        # Once previous targeted jobs have finished, a new targeted login starts cleanly (202).
        after_free = client.post(
            "/api/plugin/github/contributors-refresh",
            json={"logins": [handles[MAX_CONTRIBUTOR_LOGIN_JOBS]], "selected": True},
            headers={"origin": "http://testserver"},
        )
        assert after_free.status_code == 202 and after_free.json()["refresh"] == "started"
        _wait_for_settle(
            client, route=f"{CONTRIBUTORS_ROUTE}?login={handles[MAX_CONTRIBUTOR_LOGIN_JOBS]}"
        )
        assert all(not by_src for by_src in tracked.values())

    # forget() also clears any tracked login keys explicitly.
    from metabrowser.mirror_refresh import RefreshCoordinator

    async def _seed_and_forget() -> None:
        coord = RefreshCoordinator()
        stale_task: asyncio.Task[None] = asyncio.create_task(asyncio.sleep(0))
        await stale_task
        contributors._ACTIVE_LOGIN_KEYS[coord] = {  # pyright: ignore[reportPrivateUsage]
            CANONICAL: {"stale-key": stale_task}
        }
        contributors.forget()
        assert len(contributors._ACTIVE_LOGIN_KEYS) == 0  # pyright: ignore[reportPrivateUsage]

    asyncio.run(_seed_and_forget())


def test_superseded_targeted_login_done_callback_preserves_newer_task(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An earlier targeted login task's done callback must never evict a newer task's entry."""
    from metabrowser.mirror_refresh import RefreshCoordinator

    async def _run() -> None:
        gates = [asyncio.Event(), asyncio.Event()]
        calls = 0

        async def _gated_refresh(*_args: Any, **_kwargs: Any) -> None:
            nonlocal calls
            gate = gates[calls]
            calls += 1
            await gate.wait()

        monkeypatch.setattr(contributors, "refresh_contributors", _gated_refresh)
        coordinator = RefreshCoordinator()
        view = ContributorsView(repository=repository, coordinator=coordinator, refreshing=False)
        ask = ContributorsRefreshRequest(logins=("maintainer",), selected=True)
        key = contributors_login_job_key(repository.source, "maintainer")

        assert contributors.start_refresh(view, ask, wanted=True) == "started"
        first_task = coordinator.job(key)
        assert first_task is not None
        assert (
            contributors._ACTIVE_LOGIN_KEYS[coordinator][repository.source][key]  # pyright: ignore[reportPrivateUsage]
            is first_task
        )

        # Let first_task enter its await before releasing it.
        await asyncio.sleep(0)

        second_task: asyncio.Task[None] | None = None
        replacement_started: list[str] = []

        def _start_replacement() -> None:
            nonlocal second_task
            # Runs right after first_task completes (done() is True) and before
            # first_task's queued _on_done callback executes on this loop.
            assert first_task.done()
            replacement_started.append(contributors.start_refresh(view, ask, wanted=True))
            second_task = coordinator.job(key)

        loop = asyncio.get_running_loop()
        gates[0].set()
        loop.call_soon(_start_replacement)
        # Flush first_task.__step, _start_replacement, coordinator.forget(first_task),
        # and first_task's _on_done callback.
        await asyncio.sleep(0)
        await asyncio.sleep(0)

        assert replacement_started == ["started"]
        assert second_task is not None and second_task is not first_task
        assert first_task.done() and not second_task.done()
        assert (
            contributors._ACTIVE_LOGIN_KEYS[coordinator][repository.source][key]  # pyright: ignore[reportPrivateUsage]
            is second_task
        )
        assert contributors._is_refreshing(coordinator, repository.source) is True  # pyright: ignore[reportPrivateUsage]
        assert (
            contributors._is_refreshing(coordinator, repository.source, login="maintainer")  # pyright: ignore[reportPrivateUsage]
            is True
        )

        gates[1].set()
        await second_task
        await asyncio.sleep(0)

        assert second_task.done()
        assert coordinator not in contributors._ACTIVE_LOGIN_KEYS  # pyright: ignore[reportPrivateUsage]
        assert contributors._is_refreshing(coordinator, repository.source) is False  # pyright: ignore[reportPrivateUsage]

    asyncio.run(_run())


def test_parse_helpers_edge_cases() -> None:
    q = parse_contributors_query({"login": "octocat", "recent_limit": "999"})
    assert q.login == "octocat" and q.recent_limit == 50
    q_low = parse_contributors_query({"login": "octocat", "recent_limit": "0"})
    assert q_low.recent_limit == 1
    req = contributors_refresh_request(
        {
            "sample_oids": [f"{i:040x}" for i in range(1, 30)],
            "logins": ["Alice", "alice", *[f"u{i}" for i in range(25)]],
        }
    )
    assert len(req.sample_oids) == CONTRIBUTOR_PROFILE_BATCH_SIZE
    assert len(req.logins) == CONTRIBUTOR_PROFILE_BATCH_SIZE
    assert req.logins[0] == "Alice" and "alice" not in req.logins[1:]
    # Direct parse_commit_profiles / parse_user_profiles sanity on missing viewer/repo.
    with pytest.raises(UnreadableItemError):
        parse_commit_profiles(
            {}, requested_oids=(OID_ALICE,), expected_login=READER, fetched_at=STAMP
        )
    with pytest.raises(UnreadableItemError):
        parse_user_profiles(
            {}, requested_logins=("octocat",), expected_login=READER, fetched_at=STAMP
        )


def _write_config_aliases(cfg_dir: Path, body: str) -> Path:
    cfg_dir.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        cfg_dir.chmod(0o700)
    path = cfg_dir / "config.yml"
    path.write_text(
        "softschema:\n"
        "  contract: metabrowser.config:ApplicationConfig/v1\n"
        "  envelope: config\n"
        "  status: permissive\n"
        "config:\n"
        "  format: f01\n"
        "  written_by: 0.19.0\n"
        "  upgrades: []\n" + body,
        encoding="utf-8",
    )
    if os.name == "posix":
        path.chmod(0o600)
    return path


def test_contributor_aliases_precedence_etag_invalidation_batch_refresh_and_privacy(
    pull_origin: Origin, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    cfg_dir = tmp_path / "config"
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(cfg_dir))
    monkeypatch.setattr(pull_list, "utc_now", lambda: FETCHED_AT)

    email_override = "verified-author@private-corp.example"
    email_unlinked = "legacy-unlinked@private-corp.example"
    email_config_only = "offline-only@private-corp.example"
    email_verified_only = "plain-verified@example.com"

    git_override = contributor_id_for("Override", email_override)
    git_unlinked = contributor_id_for("Legacy", email_unlinked)
    git_config_only = contributor_id_for("Offline", email_config_only)
    git_verified_only = contributor_id_for("Verified", email_verified_only)

    # 1. Even with zero SQLite cache on disk, config aliases still surface on GET as stale.
    _write_config_aliases(
        cfg_dir,
        "  contributor_aliases:\n"
        "    global:\n"
        f"      {email_override}: global-override\n"
        f"      {email_unlinked}: unlinked-rescued\n"
        f"      {email_config_only}: offline-user\n"
        "    repos:\n"
        "      Octo/Demo:\n"
        f"        {email_override}: repo-override\n",
    )

    users = {
        "repo-override": contributor_user_node("repo-override", name="Repo Override"),
        "unlinked-rescued": contributor_user_node("unlinked-rescued", name="Unlinked Rescued"),
        "offline-user": contributor_user_node("offline-user", name="Offline User"),
        "verified-user": contributor_user_node("verified-user", name="Verified User"),
        "old-verified": contributor_user_node("old-verified", name="Old Verified"),
    }
    _gh(
        tmp_path,
        monkeypatch,
        contributor_profiles_entries(pull_origin, users=users),
    )

    with _serving(checkout) as client:
        cold = client.get(CONTRIBUTORS_ROUTE)
        assert cold.status_code == 200
        cold_body = cold.json()
        assert cold_body["state"] == "stale"
        assert cold_body["attributions_by_git_id"] == {
            git_override: "repo-override",
            git_unlinked: "unlinked-rescued",
            git_config_only: "offline-user",
        }
        assert cold_body["revision"] is not None
        cold_etag = cold.headers["etag"]
        assert (
            client.get(CONTRIBUTORS_ROUTE, headers={"if-none-match": cold_etag}).status_code == 304
        )

        # Zero raw personal emails anywhere in HTTP wire JSON or headers!
        for raw_email in (email_override, email_unlinked, email_config_only):
            assert raw_email not in cold.text
            assert raw_email not in cold_etag

        # 2. Seed SQLite commit_attributions:
        #    - OID_ALICE has verified login "old-verified" for email_override -> repo alias MUST win!
        #    - OID_UNLINKED is status="unlinked" for email_unlinked -> global alias MUST rescue it!
        #    - OID_ALICE_2 has verified login "verified-user" -> stays "verified-user"!
        build_empty_home(home)
        _stage_and_publish_source(home, SOURCE, opened=False)
        repo = ListedRepository(home, SOURCE.slug, "octo", "demo")
        publish_contributors(
            repo,
            reader=f"gh:{READER}",
            attributions=[
                CommitAttributionWrite(
                    oid=OID_ALICE,
                    login="old-verified",
                    email_hash=hash_email(email_override),
                    status="resolved",
                    resolved_at=STAMP,
                ),
                CommitAttributionWrite(
                    oid=OID_UNLINKED,
                    login=None,
                    email_hash=hash_email(email_unlinked),
                    status="unlinked",
                    resolved_at=STAMP,
                ),
                CommitAttributionWrite(
                    oid=OID_ALICE_2,
                    login="verified-user",
                    email_hash=hash_email(email_verified_only),
                    status="resolved",
                    resolved_at=STAMP,
                ),
            ],
            profiles=[],
            stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=f"gh:{READER}"),
        )

        # Unscoped GET applies exact precedence: repo > global > verified > local Git.
        r1 = client.get(CONTRIBUTORS_ROUTE)
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["attributions_by_oid"] == {
            OID_ALICE: "repo-override",
            OID_UNLINKED: "unlinked-rescued",
            OID_ALICE_2: "verified-user",
        }
        assert body1["attributions_by_git_id"] == {
            git_override: "repo-override",
            git_unlinked: "unlinked-rescued",
            git_config_only: "offline-user",
            git_verified_only: "verified-user",
        }

        # Targeted ?login= queries respect alias overrides too:
        # old-verified must NOT claim OID_ALICE; repo-override MUST claim OID_ALICE!
        r_old = client.get(f"{CONTRIBUTORS_ROUTE}?login=old-verified").json()
        assert OID_ALICE not in r_old["attributions_by_oid"]
        assert git_override not in r_old["attributions_by_git_id"]

        r_new = client.get(f"{CONTRIBUTORS_ROUTE}?login=repo-override").json()
        assert r_new["attributions_by_oid"] == {OID_ALICE: "repo-override"}
        assert r_new["attributions_by_git_id"] == {git_override: "repo-override"}

        # 3. POST batch contributors-refresh fetches GitHub profiles for repo-scoped aliases and
        #    ONLY global aliases whose email_hash matched this repository's commit_attributions!
        refresh = client.post(
            "/api/plugin/github/contributors-refresh",
            json={},
            headers={"origin": "http://testserver"},
        )
        assert refresh.status_code == 202
        assert refresh.json()["refresh"] == "started"
        settled = _wait_for_settle(client)
        assert "repo-override" in settled["profiles"]
        assert "unlinked-rescued" in settled["profiles"]
        assert "offline-user" not in settled["profiles"]
        assert settled["profiles"]["repo-override"]["name"] == "Repo Override"

        # Verify SQLite holds zero raw personal emails.
        db_bytes = _catalog_path(repo).read_bytes()
        for raw_email in (email_override, email_unlinked, email_config_only):
            assert raw_email.encode("utf-8") not in db_bytes

        # 4. Changing config.yml immediately invalidates ETag (304 -> 200) and updates revision!
        etag_before = client.get(CONTRIBUTORS_ROUTE).headers["etag"]
        assert (
            client.get(CONTRIBUTORS_ROUTE, headers={"if-none-match": etag_before}).status_code
            == 304
        )

        _write_config_aliases(
            cfg_dir,
            "  contributor_aliases:\n"
            "    global:\n"
            f"      {email_override}: global-override\n"
            f"      {email_unlinked}: unlinked-rescued\n",
        )
        r_after = client.get(CONTRIBUTORS_ROUTE, headers={"if-none-match": etag_before})
        assert r_after.status_code == 200
        assert r_after.headers["etag"] != etag_before
        body_after = r_after.json()
        assert body_after["revision"] != settled["revision"]
        # With repo override removed, global alias now wins for email_override!
        assert body_after["attributions_by_oid"][OID_ALICE] == "global-override"
        assert body_after["attributions_by_git_id"][git_override] == "global-override"
        assert git_config_only not in body_after["attributions_by_git_id"]

        # 5. Broken config.yml degrades gracefully on GET rather than returning 500.
        _write_config_aliases(
            cfg_dir,
            "  contributor_aliases:\n    global:\n      not-an-email: '@broken'\n",
        )
        r_degraded = client.get(CONTRIBUTORS_ROUTE)
        assert r_degraded.status_code == 200
        degraded_body = r_degraded.json()
        assert degraded_body["attributions_by_oid"][OID_ALICE] == "old-verified"


def test_effective_batch_logins_scopes_global_aliases_to_repo_commit_attributions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Batch refresh fetches repo-scoped aliases + ONLY global aliases seen in this repo."""
    home = tmp_path / "home"
    cfg_dir = tmp_path / "config"
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(cfg_dir))
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    repo = ListedRepository(home, SOURCE.slug, "octo", "demo")

    email_repo_only = "repo-scoped@example.com"
    email_global_matched = "global-matched@example.com"
    email_global_unrelated = "global-unrelated@other-project.example"
    email_shadowed = "shadowed@example.com"

    _write_config_aliases(
        cfg_dir,
        "  contributor_aliases:\n"
        "    global:\n"
        f"      {email_global_matched}: matched-global-login\n"
        f"      {email_global_unrelated}: unrelated-global-login\n"
        f"      {email_shadowed}: shadowed-global-login\n"
        "    repos:\n"
        "      octo/demo:\n"
        f"        {email_repo_only}: repo-only-login\n"
        f"        {email_shadowed}: repo-winning-login\n"
        "      other/project:\n"
        f"        {email_global_unrelated}: other-repo-login\n",
    )

    ask = ContributorsRefreshRequest(sample_oids=(OID_ALICE,), logins=("explicit-login",))
    assert ask.is_targeted_login is False

    # Before any commit_attributions exist in octo/demo, ONLY explicit + repo-scoped aliases apply.
    cold_logins = contributors._effective_batch_logins(repo, ask)  # pyright: ignore[reportPrivateUsage]
    assert cold_logins == ("explicit-login", "repo-only-login", "repo-winning-login")
    assert "matched-global-login" not in cold_logins
    assert "unrelated-global-login" not in cold_logins
    assert "shadowed-global-login" not in cold_logins

    # Seed a commit_attributions row for email_global_matched (status="unlinked") in octo/demo.
    publish_contributors(
        repo,
        reader=f"gh:{READER}",
        attributions=[
            CommitAttributionWrite(
                oid=OID_UNLINKED,
                login=None,
                email_hash=hash_email(email_global_matched),
                status="unlinked",
                resolved_at=STAMP,
            ),
        ],
        profiles=[],
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=f"gh:{READER}"),
    )

    scoped_logins = contributors._effective_batch_logins(repo, ask)  # pyright: ignore[reportPrivateUsage]
    assert scoped_logins == (
        "explicit-login",
        "matched-global-login",
        "repo-only-login",
        "repo-winning-login",
    )
    assert "unrelated-global-login" not in scoped_logins
    assert "shadowed-global-login" not in scoped_logins

    # Targeted single-profile clicks never get expanded with alias logins.
    targeted_ask = ContributorsRefreshRequest(
        sample_oids=(), logins=("clicked-login",), selected=True
    )
    assert targeted_ask.is_targeted_login is True
    assert (
        contributors._effective_batch_logins(repo, targeted_ask)  # pyright: ignore[reportPrivateUsage]
        == ("clicked-login",)
    )
    # The same login asked for as a batch is one: the request's shape decides nothing.
    batch_of_one = ContributorsRefreshRequest(logins=("clicked-login",))
    assert batch_of_one.is_targeted_login is False
    assert contributors._effective_batch_logins(repo, batch_of_one)[0] == "clicked-login"  # pyright: ignore[reportPrivateUsage]
    assert len(contributors._effective_batch_logins(repo, batch_of_one)) > 1  # pyright: ignore[reportPrivateUsage]
    # Only a request for exactly one contributor can say a reader selected them.
    for sample_oids, logins, speculative in (
        ((), (), False),
        ((), ("one", "two"), False),
        ((OID_ALICE,), ("one",), False),
        ((), ("one",), True),
    ):
        with pytest.raises(ValueError, match="selected"):
            ContributorsRefreshRequest(
                sample_oids=sample_oids, logins=logins, speculative=speculative, selected=True
            )


def test_sqlite_issues_join_explain_query_plan_and_recent_issues(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Contributors snapshot joins cached v9 ``issues`` via ``issues_author_number``."""
    from tests.github_pull_fixture import seed_issue_catalog

    issue_items: list[dict[str, Any]] = [
        {
            "number": 101,
            "title": "Open issue by octocat",
            "state": "open",
            "state_reason": None,
            "user": {"login": "octocat", "type": "User"},
            "created_at": "2026-09-10T10:00:00Z",
            "updated_at": "2026-09-16T10:00:00Z",
            "closed_at": None,
            "comments": 3,
            "labels": [],
            "assignees": [],
            "milestone": None,
            "locked": False,
            "html_url": f"{CANONICAL}/issues/101",
        },
        {
            "number": 102,
            "title": "Completed issue by octocat",
            "state": "closed",
            "state_reason": "completed",
            "user": {"login": "octocat", "type": "User"},
            "created_at": "2026-09-11T10:00:00Z",
            "updated_at": "2026-09-16T11:00:00Z",
            "closed_at": "2026-09-16T11:00:00Z",
            "comments": 1,
            "labels": [],
            "assignees": [],
            "milestone": None,
            "locked": False,
            "html_url": f"{CANONICAL}/issues/102",
        },
        {
            "number": 103,
            "title": "Not planned issue by octocat",
            "state": "closed",
            "state_reason": "not_planned",
            "user": {"login": "octocat", "type": "User"},
            "created_at": "2026-09-12T10:00:00Z",
            "updated_at": "2026-09-16T12:00:00Z",
            "closed_at": "2026-09-16T12:00:00Z",
            "comments": 0,
            "labels": [],
            "assignees": [],
            "milestone": None,
            "locked": False,
            "html_url": f"{CANONICAL}/issues/103",
        },
        {
            "number": 104,
            "title": "Maintainer issue",
            "state": "open",
            "state_reason": None,
            "user": {"login": "maintainer", "type": "User"},
            "created_at": "2026-09-13T10:00:00Z",
            "updated_at": "2026-09-16T13:00:00Z",
            "closed_at": None,
            "comments": 2,
            "labels": [],
            "assignees": [],
            "milestone": None,
            "locked": False,
            "html_url": f"{CANONICAL}/issues/104",
        },
    ]
    seed_issue_catalog(repository, issue_items, reader=READER, fetched_at=STAMP)

    # Verify SQLite uses ``issues_author_number`` for both targeted counts and recent_issues.
    with sqlite3.connect(_catalog_path(repository)) as db:
        plan_counts = " ".join(
            str(r[3])
            for r in db.execute(
                "EXPLAIN QUERY PLAN SELECT MIN(author), COUNT(*) FROM issues "
                "WHERE author COLLATE NOCASE IN (?) GROUP BY author COLLATE NOCASE",
                ("octocat",),
            ).fetchall()
        )
        assert "INDEX issues_author_number" in plan_counts
        plan_recent = " ".join(
            str(r[3])
            for r in db.execute(
                "EXPLAIN QUERY PLAN SELECT number, body FROM issues "
                "WHERE author = ? COLLATE NOCASE ORDER BY number DESC LIMIT ?",
                ("octocat", 10),
            ).fetchall()
        )
        assert "USING INDEX issues_author_number" in plan_recent

    view = ContributorsView(repository=repository, coordinator=None, refreshing=False)
    summary = contributors_envelope(view)
    assert summary["issues_limited"] is False
    assert summary["recent_issues"] == []
    assert summary["issues_by_login"]["octocat"] == {
        "open": 1,
        "completed": 1,
        "not_planned": 1,
        "closed": 2,
        "total": 3,
    }
    assert summary["issues_by_login"]["maintainer"] == {
        "open": 1,
        "completed": 0,
        "not_planned": 0,
        "closed": 0,
        "total": 1,
    }

    targeted = contributors_envelope(view, login="OCTOCAT", recent_limit=2)
    assert list(targeted["issues_by_login"]) == ["octocat"]
    assert [i["number"] for i in targeted["recent_issues"]] == [103, 102]
    assert targeted["recent_issues"][0]["href"] == "/issue/103"
    assert targeted["recent_issues"][0]["state_reason"] == "not_planned"
    assert targeted["recent_issues"][1]["href"] == "/issue/102"
    assert targeted["recent_issues"][1]["state_reason"] == "completed"

    monkeypatch.setattr(contributors, "_CONTRIBUTOR_PULLS_SCAN_ROWS", 2)
    limited = contributors_envelope(view)
    assert limited["issues_limited"] is True
