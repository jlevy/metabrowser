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
    CONTRIBUTORS_ROUTE,
    MAX_CONTRIBUTORS_REFRESH_REQUEST_BYTES,
    CommitAttributionWrite,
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
    client: TestClient, *, route: str = CONTRIBUTORS_ROUTE, timeout_s: float = 5.0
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

    # Unpushed commit was NOT cached as unlinked, so once pushed it resolves on auto refresh!
    commits[OID_UNPUSHED] = {
        "oid": OID_UNPUSHED,
        "author": {"email": "alice@example.com", "name": "Alice", "user": alice},
    }
    _gh(tmp_path, monkeypatch, contributor_profiles_entries(commits=commits))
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
    assert not refresh_wanted(repository, ContributorsRefreshRequest(logins=("octocat",)))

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
    assert refresh_wanted(repository, ContributorsRefreshRequest(logins=("octocat",)))

    # Above floor, exhausting SPECULATIVE_CORE_PER_HOUR blocks speculative=True while admitting
    # visible automatic batch (speculative=False)!
    gh_budget.forget()
    now_t = FETCHED_AT + timedelta(seconds=3601)
    with gh_budget.speculative():
        gh_budget.spent(gh_budget.SPECULATIVE_CORE_PER_HOUR, now=now_t)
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
                "EXPLAIN QUERY PLAN SELECT author, COUNT(*), "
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

        # Repeat POST while fresh returns 200 not_due with 0 GraphQL points.
        _ = logged_gh_calls(tmp_path)
        not_due = client.post(
            "/api/plugin/github/contributors-refresh",
            json=payload_dict,
            headers={"origin": "http://testserver"},
        )
        assert not_due.status_code == 200
        assert not_due.json()["refresh"] == "not_due"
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

        # Meanwhile, an explicit targeted single-profile click uses its OWN coordinator key
        # (does NOT join or starve behind the background batch) and runs as readers_own/visible!
        click = client.post(
            "/api/plugin/github/contributors-refresh",
            json={"logins": ["maintainer"]},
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
