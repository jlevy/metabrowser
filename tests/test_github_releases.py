"""Tests for cached paginated GitHub Releases (``releases.py``), ``repo_ops`` + ``ProviderBlobStore``
storage, offline fallback to ``repo_metadata``, multi-owner release-notes spillover, and routes."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sqlite3
import stat
import subprocess
import time
from collections.abc import Generator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser import paths_safe
from metabrowser.builtin_plugins.github import (
    activity,
    gh,
    gh_budget,
    gh_lists,
    pull_catalog,
    pull_list,
    releases,
    repo_metadata,
)
from metabrowser.builtin_plugins.github.gh_lists import PageTooLargeError, utc_stamp
from metabrowser.builtin_plugins.github.pull_catalog import (
    CATALOG_SCHEMA,
    catalog_blob_store,
    read_catalog,
    write_repo_op,
)
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp, clear_pulls
from metabrowser.builtin_plugins.github.releases import (
    RELEASES_ROUTE,
    REPO_RELEASES_BLOB_KIND,
    REPO_RELEASES_FRESH_FOR_S,
    ReleasePage,
    ReleasesQuery,
    ReleasesRequestError,
    ReleasesView,
    RepoReleasesBlob,
    StaleReleasesCursorError,
    compute_releases_revision,
    envelope_etag,
    format_releases_cursor,
    parse_releases_cursor,
    parse_releases_query,
    parse_rest_release,
    publish_repo_releases,
    read_repo_releases,
    refresh_repo_releases,
    refresh_wanted,
    releases_envelope,
    releases_refresh_request,
)
from metabrowser.builtin_plugins.github.repo_metadata import (
    RELEASE_NOTES_BLOB_KIND,
    REPO_METADATA_INLINE_RELEASE_NOTES_BYTES,
    parse_repo_pulse_meta,
    publish_repo_metadata,
    read_release_notes,
    release_notes_entity_key,
)
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from metabrowser.cache.paths import source_pulls_blobs, source_pulls_directory
from metabrowser.cache.provider_blobs import blob_relative_path
from metabrowser.server import app
from metabrowser.settings import (
    REPO_RELEASES_DEFAULT_LIMIT,
    REPO_RELEASES_MAX_LIMIT,
    REPO_RELEASES_MAX_PAGES,
)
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
    HOSTILE_COMMENT,
    READER,
    account,
    allowlist_violations,
    git_env,
    head_item,
    install_fake_gh,
    logged_gh_calls,
    make_v5_catalog,
    make_v6_catalog,
    make_v7_catalog,
    ok,
    releases_entries,
    releases_link,
    releases_page_path,
    repo_metadata_data,
    rest_release_item,
    seed_catalog,
)
from tests.required_tools import needs_git

SOURCE = FixtureSource("https", CANONICAL)
STAMP = FETCHED_AT.isoformat().replace("+00:00", "Z")


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


@pytest.fixture
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    clock = [FETCHED_AT]
    monkeypatch.setattr(pull_list, "utc_now", lambda: clock[0])
    return clock


def _install_gh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    api: dict[str, Any],
    *,
    login: str = READER,
    api_failure: dict[str, Any] | None = None,
) -> Path:
    env = install_fake_gh(
        tmp_path,
        {"auth": account(login), "api": api, "api_failure": api_failure},
    )
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    gh.forget_account()
    return tmp_path


def _catalog_db_path(repo: ListedRepository) -> Path:
    return repo.home / source_pulls_directory(repo.slug) / "catalog.sqlite3"


def _sample_rest_releases(
    count: int = 15,
    *,
    spilled_indices: frozenset[int] = frozenset({1}),
    big_note_marker: str = "Spilled release detail line.",
) -> list[dict[str, Any]]:
    """Build *count* newest-first REST release items (indices ``count`` down to ``1``)."""
    big_body = "## Big Notes\n\n" + (f"- {big_note_marker}\n" * 160)
    assert len(big_body.encode("utf-8")) > REPO_METADATA_INLINE_RELEASE_NOTES_BYTES
    items: list[dict[str, Any]] = []
    for num in range(count, 0, -1):
        day = ((num - 1) % 28) + 1
        month = 9 if num > 28 else 8
        items.append(
            rest_release_item(
                num,
                tag_name=f"v1.{num}.0",
                node_id=f"RE_kwDOrel{num:04d}",
                name=f"Demo 1.{num}.0",
                body=big_body if num in spilled_indices else f"Notes for v1.{num}.0.",
                prerelease=(num == count - 1),
                published_at=f"2026-{month:02d}-{day:02d}T12:00:00Z",
            )
        )
    return items


def _seed_releases(
    repo: ListedRepository,
    items: list[dict[str, Any]],
    *,
    reader: str = f"gh:{READER}",
    fetched_at: str = STAMP,
    complete: bool = True,
    truncated: bool = False,
    etag: str | None = 'W/"rel-page-1"',
) -> str:
    spilled: dict[str, bytes] = {}
    parsed = tuple(
        rel for item in items if (rel := parse_rest_release(item, spilled=spilled)) is not None
    )
    pages = tuple(
        ReleasePage(
            etag=etag if idx == 0 else None,
            has_next=(idx + 100 < len(parsed)) or (not complete),
            releases=parsed[idx : idx + 100],
        )
        for idx in range(0, max(1, len(parsed)), 100)
    )
    blob = RepoReleasesBlob(
        source=repo.source,
        reader=reader,
        fetched_at=fetched_at,
        complete=complete,
        truncated=truncated,
        pages=pages,
    )
    blob_bytes = blob.model_dump_json().encode("utf-8")
    import hashlib

    digests = {k: hashlib.sha256(v).hexdigest() for k, v in spilled.items()}
    rev = compute_releases_revision(blob.all_releases(), digests)
    stamp = PullRefreshStamp(outcome="succeeded", at=fetched_at, reader=reader)
    assert publish_repo_releases(
        repo,
        reader=reader,
        blob=blob,
        blob_bytes=blob_bytes,
        revision=rev,
        stamp=stamp,
        spilled_notes=spilled,
    )
    return rev


def _seed_metadata_preview(
    repo: ListedRepository,
    *,
    reader: str = f"gh:{READER}",
    total_count: int = 25,
    preview_items: list[dict[str, Any]] | None = None,
    release_notes: str = "Bug fixes and polish.",
) -> str:
    data = repo_metadata_data(release_notes=release_notes)
    if preview_items is not None:
        nodes = [
            {
                "id": item["node_id"],
                "tagName": item["tag_name"],
                "name": item["name"],
                "isPrerelease": item["prerelease"],
                "isDraft": item["draft"],
                "publishedAt": item["published_at"],
                "url": item["html_url"],
                "description": item["body"],
                "author": {
                    "login": item["author"]["login"],
                    "avatarUrl": item["author"]["avatar_url"],
                },
            }
            for item in preview_items[:10]
        ]
        data["repository"]["latestRelease"] = (
            {k: v for k, v in nodes[0].items() if k != "description"} if nodes else None
        )
        data["repository"]["releases"] = {"totalCount": total_count, "nodes": nodes}
    payload, revision, spilled_notes = parse_repo_pulse_meta(
        data,
        expected_login=reader.removeprefix("gh:"),
        fetched_at=STAMP,
    )
    stamp = PullRefreshStamp(outcome="succeeded", at=STAMP, reader=reader)
    assert publish_repo_metadata(
        repo,
        reader=reader,
        payload=payload,
        revision=revision,
        stamp=stamp,
        spilled_notes=spilled_notes,
    )
    return revision


@contextlib.contextmanager
def _serve(root: Path, home: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    previous = paths_safe.ROOT_DIR
    reset_source_session()
    paths_safe._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    try:
        with TestClient(app) as client:
            yield client
    finally:
        reset_source_session()
        paths_safe._set_root_dir(previous)  # pyright: ignore[reportPrivateUsage]


def _wait_idle(client: TestClient, route: str, *, timeout_s: float = 15.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        response = client.get(route)
        assert response.status_code == 200, response.text
        body = response.json()
        if not body.get("refreshing"):
            return body
        time.sleep(0.02)
    raise AssertionError(f"{route} stayed refreshing past {timeout_s}s")


def _init_git_repo_with_plain_tags(
    path: Path, *, remote_url: str | None = CANONICAL + ".git"
) -> None:
    """Create a Git checkout with plain annotated and lightweight tags (no GitHub releases)."""
    path.mkdir(parents=True, exist_ok=True)
    env = git_env(path)

    def git(*args: str) -> str:
        out = subprocess.run(
            ["git", "-C", str(path), *args],
            check=True,
            capture_output=True,
            text=True,
            env={
                **env,
                "GIT_AUTHOR_NAME": "Alice",
                "GIT_AUTHOR_EMAIL": "alice@example.com",
                "GIT_COMMITTER_NAME": "Alice",
                "GIT_COMMITTER_EMAIL": "alice@example.com",
                "GIT_AUTHOR_DATE": "2026-09-14T10:00:00Z",
                "GIT_COMMITTER_DATE": "2026-09-14T10:00:00Z",
            },
        )
        return out.stdout.strip()

    git("init", "-q", "--initial-branch=main", ".")
    if remote_url is not None:
        git("remote", "add", "origin", remote_url)
    (path / "README.md").write_text("# Demo\n", encoding="utf-8")
    git("add", "README.md")
    git("commit", "-q", "-m", "Initial import")
    git("tag", "v9.9.9-lightweight-tag")
    git("tag", "-a", "v9.9.8-annotated-tag", "-m", "Plain Git tag, not a GitHub release")


# ── 1. Zero CATALOG_SCHEMA bump, PK B-tree range scan, newer_cache, chmod 500 ──


def test_storage_keeps_schema_v8_decoupled_from_checkpoint_and_uses_pk_index(
    repository: ListedRepository,
    fixed_clock: list[Any],
) -> None:
    assert CATALOG_SCHEMA == 8
    seed_catalog(repository, [head_item(7, "feat/one", "Feature one", state="open")])
    before_state = read_catalog(repository.home, repository.slug)
    assert before_state is not None

    rev = _seed_releases(repository, _sample_rest_releases(15))
    after_state = read_catalog(repository.home, repository.slug)
    assert after_state is not None
    assert after_state.revision == before_state.revision

    row, blob = read_repo_releases(repository.home, repository.slug, repository.source)
    assert row is not None and row.revision == rev and row.cached_count == 15
    assert blob is not None and len(blob.all_releases()) == 15

    db_path = _catalog_db_path(repository)
    with contextlib.closing(sqlite3.connect(db_path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (8,)
        assert (
            db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='repo_releases'"
            ).fetchone()
            is None
        )
        blob_meta_row = db.execute(
            "SELECT kind, entity_key, reader FROM blob_meta WHERE kind = ?",
            (REPO_RELEASES_BLOB_KIND,),
        ).fetchone()
        assert blob_meta_row == (REPO_RELEASES_BLOB_KIND, f"gh:{READER}", f"gh:{READER}")
        plan = " ".join(
            str(entry[3])
            for entry in db.execute(
                "EXPLAIN QUERY PLAN SELECT key, body, rowid FROM repo_ops "
                "WHERE key >= ? AND key < ?",
                ("repo_releases:", "repo_releases;"),
            ).fetchall()
        )
    assert "sqlite_autoindex_repo_ops_1" in plan


def test_future_catalog_schema_refused_as_newer_cache_without_gh_calls(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    seed_catalog(repository, [head_item(7, "feat/one", "Feature one", state="open")])
    db_path = _catalog_db_path(repository)
    LOCAL_SQLITE_POOL.close_database(
        repository.home, f"sources/{repository.slug}/pulls/catalog.sqlite3"
    )
    pull_catalog.clear_warm_overlay()
    with contextlib.closing(sqlite3.connect(db_path)) as db, db:
        db.execute(f"PRAGMA user_version={CATALOG_SCHEMA + 1}")

    before_bytes = db_path.read_bytes()
    log_path = _install_gh(tmp_path, monkeypatch, releases_entries())
    asyncio.run(refresh_repo_releases(repository, retry=True))

    assert db_path.read_bytes() == before_bytes
    assert logged_gh_calls(log_path) == []
    stamp = releases.last_refresh(repository.home, repository.source)
    assert stamp is not None and stamp.outcome == "newer_cache"


@pytest.mark.skipif(os.name != "posix", reason="chmod 500 is POSIX-only")
@pytest.mark.parametrize(
    ("version", "downgrade"),
    [
        (5, make_v5_catalog),
        (6, make_v6_catalog),
        (7, make_v7_catalog),
        (8, None),
    ],
)
def test_readonly_chmod_500_v5_v6_v7_v8_caches_leave_zero_wal_or_shm_side_effects(
    repository: ListedRepository,
    version: int,
    downgrade: Any,
    fixed_clock: list[Any],
) -> None:
    seed_catalog(repository, [head_item(7, "feat/one", "Feature one", state="open")])
    items = _sample_rest_releases(15, spilled_indices=frozenset({1}))
    _seed_metadata_preview(repository, total_count=15, preview_items=items[:10])
    _seed_releases(repository, items)

    if downgrade is not None:
        downgrade(repository)

    pulls_dir = repository.home / source_pulls_directory(repository.slug)
    relative = f"sources/{repository.slug}/pulls/catalog.sqlite3"
    LOCAL_SQLITE_POOL.close_database(repository.home, relative)
    pull_catalog.clear_warm_overlay()

    db_path = _catalog_db_path(repository)
    with contextlib.closing(sqlite3.connect(db_path)) as db:
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    for sidecar in (pulls_dir / "catalog.sqlite3-wal", pulls_dir / "catalog.sqlite3-shm"):
        sidecar.unlink(missing_ok=True)
    before_names = sorted(p.name for p in pulls_dir.iterdir())
    assert "catalog.sqlite3-wal" not in before_names
    assert "catalog.sqlite3-shm" not in before_names

    db_path.chmod(0o400)
    pulls_dir.chmod(0o500)
    try:
        view = ReleasesView(repository, None, False)
        env = releases_envelope(view, query=ReleasesQuery(limit=5))
        assert env["source"] == repository.source
        assert env["state"] == "current"
        assert env["backing"] == "releases"
        assert env["complete"] is True
        assert env["total_count"] == 15
        assert len(env["rows"]) == 5
        assert env["next_after"] is not None

        # Spilled release #1 (beyond top-10 preview) renders cleanly offline across v5-v8!
        status_code, md_body, md_etag = asyncio.run(
            activity.render_release_markdown(repository, "RE_kwDOrel0001")
        )
        assert status_code == 200 and md_etag is not None
        assert "Spilled release detail line." in md_body["html"]

        after_names = sorted(p.name for p in pulls_dir.iterdir())
        assert after_names == before_names
    finally:
        pulls_dir.chmod(stat.S_IRWXU)
        db_path.chmod(0o600)


# ── 2. Offline GET, repo_metadata preview fallback, no plain-tag impersonation ─


@needs_git
def test_offline_get_plain_tags_never_impersonate_releases_and_preview_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    home = tmp_path / "home"
    build_empty_home(home)
    with _serve(plain, home, monkeypatch) as client:
        r = client.get(RELEASES_ROUTE)
        assert r.status_code == 200
        body = r.json()
        assert body["state"] == "not_github"
        assert body["reason"] == "not_github"
        assert body["rows"] == []
        assert body["total_count"] is None
        post = client.post("/api/plugin/github/releases-refresh", json={})
        assert post.status_code == 409 and post.json()["code"] == "not_github"

    checkout = tmp_path / "checkout"
    _init_git_repo_with_plain_tags(checkout)
    _stage_and_publish_source(home, SOURCE, opened=False)
    log_path = _install_gh(
        tmp_path,
        monkeypatch,
        {},
        api_failure={"stderr": "GET must never invoke gh\n", "exit": 1},
    )

    with _serve(checkout, home, monkeypatch) as client:
        # 1. Cold cache: absent, empty rows, ZERO plain Git tags impersonating releases!
        r_cold = client.get(RELEASES_ROUTE)
        assert r_cold.status_code == 200
        cold = r_cold.json()
        assert cold["state"] == "absent"
        assert cold["reason"] == "not_cached"
        assert cold["backing"] == "none"
        assert cold["rows"] == []
        assert cold["total_count"] is None
        assert "v9.9.9-lightweight-tag" not in json.dumps(cold)
        assert "v9.9.8-annotated-tag" not in json.dumps(cold)

        from metabrowser.builtin_plugins.github.pull_list_route import served_repository

        served_repo = served_repository(app)
        assert served_repo is not None

        # 2. repo_metadata preview fallback when total_count > len(preview) -> complete=False!
        sample_25 = _sample_rest_releases(25, spilled_indices=frozenset())
        _seed_metadata_preview(served_repo, total_count=25, preview_items=sample_25[:10])
        r_prev = client.get(f"{RELEASES_ROUTE}?limit=4")
        assert r_prev.status_code == 200
        prev = r_prev.json()
        assert prev["state"] == "stale"
        assert prev["backing"] == "repo_metadata"
        assert prev["complete"] is False
        assert prev["truncated"] is True
        assert prev["cached_count"] == 10
        assert prev["total_count"] == 25
        assert len(prev["rows"]) == 4
        assert prev["next_after"] is not None
        assert "v9.9.9-lightweight-tag" not in json.dumps(prev)

        # Page through all 10 preview rows via cursor.
        seen_tags = [row["tag_name"] for row in prev["rows"]]
        cursor = prev["next_after"]
        while cursor is not None:
            r_next = client.get(f"{RELEASES_ROUTE}?limit=4&after={cursor}")
            assert r_next.status_code == 200
            page = r_next.json()
            seen_tags.extend(row["tag_name"] for row in page["rows"])
            cursor = page["next_after"]
        assert seen_tags == [item["tag_name"] for item in sample_25[:10]]

        # 3. repo_metadata preview with 0 releases -> total_count=0, complete=True, rows=[]!
        _seed_metadata_preview(served_repo, total_count=0, preview_items=[])
        r_zero = client.get(RELEASES_ROUTE)
        assert r_zero.status_code == 200
        zero = r_zero.json()
        assert zero["backing"] == "repo_metadata"
        assert zero["complete"] is True
        assert zero["truncated"] is False
        assert zero["total_count"] == 0
        assert zero["rows"] == []
        assert "v9.9.9-lightweight-tag" not in json.dumps(zero)

    assert logged_gh_calls(log_path) == []


# ── 3. Pagination invariance, ETag 304, strict ASCII validation, stale cursor ─


@needs_git
def test_pagination_invariance_etag_304_strict_validation_and_stale_cursor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    checkout = tmp_path / "checkout"
    _init_git_repo_with_plain_tags(checkout)
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)

    items = _sample_rest_releases(15, spilled_indices=frozenset({1}))
    with _serve(checkout, home, monkeypatch) as client:
        assert client.get(RELEASES_ROUTE).status_code == 200
        from metabrowser.builtin_plugins.github.pull_list_route import served_repository

        served_repo = served_repository(app)
        assert served_repo is not None
        _seed_releases(served_repo, items)

        # Page-cut invariance across several limits.
        expected_ids = [item["node_id"] for item in items]
        for limit in (1, 3, 5, 10, 15, 100):
            collected: list[str] = []
            cursor: str | None = None
            while True:
                url = f"{RELEASES_ROUTE}?limit={limit}" + (f"&after={cursor}" if cursor else "")
                resp = client.get(url)
                assert resp.status_code == 200, resp.text
                body = resp.json()
                assert body["complete"] is True
                assert body["total_count"] == 15
                assert body["cached_count"] == 15
                collected.extend(row["id"] for row in body["rows"])
                cursor = body["next_after"]
                if cursor is None:
                    break
            assert collected == expected_ids

        # Scoped ETag + 304 Not Modified (fresh_for_s excluded from ETag).
        r1 = client.get(f"{RELEASES_ROUTE}?limit=5")
        assert r1.status_code == 200
        etag = r1.headers["etag"]
        assert etag.startswith('"') and etag.endswith('"')
        fixed_clock[0] = FETCHED_AT + timedelta(seconds=30)
        r304 = client.get(f"{RELEASES_ROUTE}?limit=5", headers={"if-none-match": etag})
        assert r304.status_code == 304

        # Stale cursor -> 409 releases_stale.
        old_cursor = r1.json()["next_after"]
        assert old_cursor is not None
        fixed_clock[0] = FETCHED_AT + timedelta(seconds=60)
        _seed_releases(
            served_repo,
            _sample_rest_releases(16, spilled_indices=frozenset({1})),
            fetched_at=utc_stamp(fixed_clock[0]),
        )
        r_stale = client.get(f"{RELEASES_ROUTE}?limit=5&after={old_cursor}")
        assert r_stale.status_code == 409
        assert r_stale.json()["code"] == "releases_stale"

        # Strict ASCII integer & cursor validation -> 400 invalid_request.
        current_gen = client.get(RELEASES_ROUTE).json()["generation"]
        bad_queries = [
            "limit=0",
            "limit=-1",
            f"limit={REPO_RELEASES_MAX_LIMIT + 1}",
            "limit=01",
            "limit=+5",
            "limit=%205",
            "limit=abc",
            "limit=1.5",
            "limit=",
            "limit=%D9%A1",  # Arabic-Indic digit ١ (non-ASCII decimal!)
            "limit=5&limit=10",
            "after=",
            "after=bogus",
            f"after=v1:{current_gen}:0",
            f"after=v1:{current_gen}:01",
            f"after=v1:{current_gen}:999",  # past end of 16 cached releases
            f"after=v1:{current_gen}:1&after=v1:{current_gen}:2",
            "unknown=1",
        ]
        for query_str in bad_queries:
            bad = client.get(f"{RELEASES_ROUTE}?{query_str}")
            assert bad.status_code == 400, (query_str, bad.status_code, bad.text)
            assert bad.json()["code"] == "invalid_request"

        # POST body strict validation -> 400.
        assert (
            client.post("/api/plugin/github/releases-refresh", json={"unknown": True}).status_code
            == 400
        )
        assert (
            client.post("/api/plugin/github/releases-refresh", json={"retry": "yes"}).status_code
            == 400
        )
        assert (
            client.post("/api/plugin/github/releases-refresh", json={"speculative": 1}).status_code
            == 400
        )


# ── 4. Multi-page REST refresh, 304 zero-cost, single-flight, not_due, caps ──


def test_multipage_rest_refresh_conditional_304_spends_zero_points_and_keeps_revision(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    # 125 releases across 2 REST pages (100 + 25), with spilled notes on page 1 (#125) and page 2 (#1).
    items = _sample_rest_releases(125, spilled_indices=frozenset({125, 1}))
    log_path = _install_gh(tmp_path, monkeypatch, releases_entries(items))

    asyncio.run(refresh_repo_releases(repository))
    row1, blob1 = read_repo_releases(repository.home, repository.slug, repository.source)
    assert row1 is not None and blob1 is not None
    assert row1.complete is True and row1.truncated is False
    assert row1.cached_count == 125 and row1.total_count == 125
    assert len(blob1.pages) == 2
    assert blob1.pages[0].etag is not None and blob1.pages[0].has_next is True
    assert blob1.pages[1].etag is not None and blob1.pages[1].has_next is False

    view = ReleasesView(repository, None, False)
    env1 = releases_envelope(view, query=ReleasesQuery(limit=REPO_RELEASES_DEFAULT_LIMIT))
    etag1 = envelope_etag(env1)
    assert env1["state"] == "current" and env1["total_count"] == 125

    assert len(logged_gh_calls(log_path)) >= 3  # user + page 1 + page 2
    spent_after_first = gh_budget.automatic_spent(fixed_clock[0])
    assert spent_after_first >= 2

    # Fresh -> refresh_wanted is False, zero gh calls.
    assert not refresh_wanted(repository)
    asyncio.run(refresh_repo_releases(repository))
    assert logged_gh_calls(log_path) == []

    # Advance past TTL -> both pages return 304, spending ZERO core points, keeping exact revision
    # AND keeping spilled notes on both pages intact!
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_RELEASES_FRESH_FOR_S + 10)
    assert refresh_wanted(repository)
    asyncio.run(refresh_repo_releases(repository))

    row2, blob2 = read_repo_releases(repository.home, repository.slug, repository.source)
    assert row2 is not None and blob2 is not None
    assert row2.revision == row1.revision
    assert row2.cached_count == 125
    assert gh_budget.automatic_spent(fixed_clock[0]) == spent_after_first

    # Spilled notes on BOTH page 1 and page 2 survive the 304 refresh intact!
    for rel_id in ("RE_kwDOrel0125", "RE_kwDOrel0001"):
        note = read_release_notes(
            repository.home, repository.slug, f"release-{rel_id}", reader=f"gh:{READER}"
        )
        assert note is not None and "Spilled release detail line." in note.description

    # If a spilled blob file is deleted from disk, the next refresh drops that page's ETag and self-heals!
    scoped_key = release_notes_entity_key(f"gh:{READER}", "release-RE_kwDOrel0001")
    meta = catalog_blob_store(repository.home, repository.slug).read_meta(
        RELEASE_NOTES_BLOB_KIND, scoped_key
    )
    assert meta is not None
    blob_file = repository.home / blob_relative_path(
        source_pulls_blobs(repository.slug), meta.blob_sha256
    )
    blob_file.unlink()
    assert (
        read_release_notes(
            repository.home, repository.slug, "release-RE_kwDOrel0001", reader=f"gh:{READER}"
        )
        is None
    )

    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_RELEASES_FRESH_FOR_S * 2 + 20)
    asyncio.run(refresh_repo_releases(repository))
    healed_note = read_release_notes(
        repository.home, repository.slug, "release-RE_kwDOrel0001", reader=f"gh:{READER}"
    )
    assert healed_note is not None and "Spilled release detail line." in healed_note.description
    assert etag1.startswith('"') and etag1.endswith('"')


def test_304_with_new_link_header_advances_to_next_page_and_unconditional_304_preserves_lkg(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    # Start with 100 releases on page 1 (complete, no next link).
    page1_items = _sample_rest_releases(100, spilled_indices=frozenset())
    api1 = releases_entries(page1_items)
    _install_gh(tmp_path, monkeypatch, api1)
    asyncio.run(refresh_repo_releases(repository))
    row1, blob1 = read_repo_releases(repository.home, repository.slug, repository.source)
    assert row1 is not None and blob1 is not None and row1.cached_count == 100 and row1.complete

    # Now page 1 answers 304 (same ETag) WITH Link: rel="next", and page 2 has 5 older releases.
    older_5 = [
        rest_release_item(900 + i, tag_name=f"v0.{i}.0", node_id=f"RE_old{i}") for i in range(5)
    ]
    p1_path = releases_page_path(1)
    p2_path = releases_page_path(2)
    api2 = {
        p1_path: {
            **api1[p1_path],
            "headers": {**api1[p1_path]["headers"], **releases_link(1, 2)},
        },
        p2_path: ok(p2_path, older_5),
    }
    _install_gh(tmp_path, monkeypatch, api2)
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_RELEASES_FRESH_FOR_S + 5)
    asyncio.run(refresh_repo_releases(repository))
    row2, blob2 = read_repo_releases(repository.home, repository.slug, repository.source)
    assert row2 is not None and blob2 is not None
    assert row2.cached_count == 105 and row2.complete is True and len(blob2.pages) == 2

    # Unconditional 304 when page has no ETag -> refuses gh_failed and preserves last-known-good!
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_RELEASES_FRESH_FOR_S * 2 + 10)
    rev_no_etag = _seed_releases(
        repository,
        page1_items[:3],
        fetched_at=utc_stamp(fixed_clock[0]),
        etag=None,
    )
    _install_gh(
        tmp_path,
        monkeypatch,
        {p1_path: {"status": 304, "headers": {}, "body": None}},
    )
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_RELEASES_FRESH_FOR_S * 3 + 20)
    asyncio.run(refresh_repo_releases(repository, retry=True))
    after, after_blob = read_repo_releases(repository.home, repository.slug, repository.source)
    assert after is not None and after_blob is not None
    assert after.revision == rev_no_etag
    assert after.last_refresh.outcome == "gh_failed"
    assert len(after_blob.all_releases()) == 3


def test_page_too_large_steps_down_and_overflow_records_backoff_preserving_lkg(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    items = _sample_rest_releases(6, spilled_indices=frozenset())
    _install_gh(tmp_path, monkeypatch, releases_entries(items))
    seen_paths: list[str] = []
    real_get_response = gh_lists.get_response

    async def stepdown_get_response(path: str, *, etag: str | None, now: Any) -> Any:
        seen_paths.append(path)
        if "per_page=100" in path:
            raise PageTooLargeError("exceeded GH_API_MAX_BYTES")
        if "per_page=50&page=1" in path:
            return gh.GhResponse(
                status=200,
                headers={"etag": 'W/"partial-50"'},
                body=json.dumps(items).encode("utf-8"),
            )
        return await real_get_response(path, etag=etag, now=now)

    monkeypatch.setattr(releases, "get_response", stepdown_get_response)
    asyncio.run(refresh_repo_releases(repository))

    row1, blob1 = read_repo_releases(repository.home, repository.slug, repository.source)
    assert row1 is not None and blob1 is not None
    assert row1.last_refresh.outcome == "succeeded"
    assert row1.cached_count == 6 and row1.complete is True
    # Stepped-down page must NOT save partial-page ETag.
    assert blob1.pages[0].etag is None
    assert seen_paths == [
        "repos/octo/demo/releases?per_page=100&page=1",
        "repos/octo/demo/releases?per_page=50&page=1",
    ]

    # When even per_page=1 overflows, records record_too_large with backoff and preserves LKG!
    fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_RELEASES_FRESH_FOR_S + 20)
    prior_rev = row1.revision
    overflow_paths: list[str] = []
    real_gh_api = gh.gh_api

    async def overflowing_gh_api(path: str, *, etag: str | None = None, now: Any = None) -> Any:
        if "/releases?" in path:
            overflow_paths.append(path)
            raise gh.GhOutputTooLargeError("too large", state="gh_failed")
        return await real_gh_api(path, etag=etag, now=now)

    monkeypatch.setattr(releases, "get_response", real_get_response)
    monkeypatch.setattr(gh_lists, "gh_api", overflowing_gh_api)
    asyncio.run(refresh_repo_releases(repository, retry=True))

    assert overflow_paths == [
        f"repos/octo/demo/releases?per_page={size}&page=1" for size in (100, 50, 25, 10, 5, 1)
    ]
    row2, blob2 = read_repo_releases(repository.home, repository.slug, repository.source)
    assert row2 is not None and blob2 is not None
    assert row2.revision == prior_rev
    assert row2.last_refresh.outcome == "record_too_large"
    assert not refresh_wanted(repository)


def test_stepdown_from_per_page_25_at_offsets_25_and_75_keeps_exact_alignment(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    """A1: stepping down from ``per_page=25`` at ``offset=25`` / ``75`` must skip ``10`` (misaligned)."""
    items = _sample_rest_releases(105, spilled_indices=frozenset())
    _install_gh(tmp_path, monkeypatch, releases_entries(items))
    seen_queries: list[tuple[int, int]] = []

    async def aligned_stepdown_get_response(path: str, *, etag: str | None, now: Any) -> Any:
        from urllib.parse import parse_qs, urlsplit

        qs = parse_qs(urlsplit(path).query)
        per_page = int(qs["per_page"][0])
        page = int(qs["page"][0])
        seen_queries.append((per_page, page))

        # Force step-down on page 1 at offset=0 (100, 50), offset=25 (25), offset=50 (50),
        # and offset=75 (25) — exercising every non-10-divisible boundary!
        if (per_page, page) in {(100, 1), (50, 1), (25, 2), (50, 2), (25, 4)}:
            raise PageTooLargeError("exceeded GH_API_MAX_BYTES")

        start = (page - 1) * per_page
        chunk = items[start : start + per_page]
        has_more = start + per_page < len(items)
        headers: dict[str, str] = {}
        if has_more:
            headers["link"] = (
                f'<https://api.github.com/repos/octo/demo/releases?per_page={per_page}&page={page + 1}>; rel="next"'
            )
        return gh.GhResponse(
            status=200,
            headers=headers,
            body=json.dumps(chunk).encode("utf-8"),
        )

    monkeypatch.setattr(releases, "get_response", aligned_stepdown_get_response)
    asyncio.run(refresh_repo_releases(repository))

    # Misaligned per_page=10 at offset=25 (page=3) or offset=75 (page=8) must NEVER be requested!
    assert (10, 3) not in seen_queries
    assert (10, 8) not in seen_queries
    # Must step directly from per_page=25 to per_page=5 at offset=25 (page=6) and offset=75 (page=16).
    assert (5, 6) in seen_queries
    assert (5, 16) in seen_queries

    row, blob = read_repo_releases(repository.home, repository.slug, repository.source)
    assert row is not None and blob is not None
    assert row.last_refresh.outcome == "succeeded"
    assert row.complete is True
    assert row.truncated is False
    assert row.cached_count == 105
    assert row.total_count == 105
    assert len(blob.pages) == 2
    assert len(blob.pages[0].releases) == 100
    assert len(blob.pages[1].releases) == 5
    fetched_ids = [rel.id for rel in blob.all_releases()]
    expected_ids = [item["node_id"] for item in items]
    assert fetched_ids == expected_ids
    assert len(fetched_ids) == len(set(fetched_ids)) == 105


def test_max_pages_cap_marks_incomplete_and_truncated_with_metadata_total_count(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    # Build REPO_RELEASES_MAX_PAGES + 1 pages -> capped at REPO_RELEASES_MAX_PAGES.
    api: dict[str, Any] = {}
    for page_num in range(1, REPO_RELEASES_MAX_PAGES + 2):
        path = releases_page_path(page_num)
        chunk = [
            rest_release_item(
                page_num * 1000 + idx,
                tag_name=f"v{page_num}.{idx}.0",
                node_id=f"RE_p{page_num}_{idx:03d}",
                published_at="2026-09-10T12:00:00Z",
            )
            for idx in range(2)
        ]
        headers = (
            releases_link(page_num, REPO_RELEASES_MAX_PAGES + 1)
            if page_num <= REPO_RELEASES_MAX_PAGES
            else None
        )
        api[path] = ok(path, chunk, headers)

    _install_gh(tmp_path, monkeypatch, api)
    asyncio.run(refresh_repo_releases(repository))

    row, blob = read_repo_releases(repository.home, repository.slug, repository.source)
    assert row is not None and blob is not None
    assert row.complete is False and row.truncated is True
    assert row.total_count is None
    assert len(blob.pages) == REPO_RELEASES_MAX_PAGES

    # Without repo_metadata, total_count stays honest None; with repo_metadata, reports remote total.
    view = ReleasesView(repository, None, False)
    env_no_meta = releases_envelope(view)
    assert env_no_meta["complete"] is False
    assert env_no_meta["truncated"] is True
    assert env_no_meta["total_count"] is None

    _seed_metadata_preview(repository, total_count=1_234, preview_items=[])
    env_with_meta = releases_envelope(view)
    assert env_with_meta["complete"] is False
    assert env_with_meta["total_count"] == 1_234


@needs_git
def test_post_single_flight_joining_and_not_due_reads_one_sqlite_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    checkout = tmp_path / "checkout"
    _init_git_repo_with_plain_tags(checkout)
    home = tmp_path / "home"
    build_empty_home(home)
    items = _sample_rest_releases(15, spilled_indices=frozenset({1}))
    _install_gh(tmp_path, monkeypatch, releases_entries(items))

    with _serve(checkout, home, monkeypatch) as client:
        # Start refresh -> 202 started; wait until settled -> current.
        res1 = client.post("/api/plugin/github/releases-refresh", json={})
        assert res1.status_code == 202
        body1 = res1.json()
        assert body1["refresh"] == "started"
        assert body1["status_route"] == RELEASES_ROUTE
        settled = _wait_idle(client, RELEASES_ROUTE)
        assert settled["state"] == "current"
        assert settled["backing"] == "releases"
        assert settled["total_count"] == 15

        # While fresh, POST returns 200 not_due and performs strictly ONE SQLite snapshot!
        calls = 0
        real_read = releases.read_releases_snapshot

        def counted(*args: Any, **kwargs: Any) -> Any:
            nonlocal calls
            calls += 1
            return real_read(*args, **kwargs)

        monkeypatch.setattr(releases, "read_releases_snapshot", counted)
        res2 = client.post("/api/plugin/github/releases-refresh", json={})
        assert res2.status_code == 200
        assert res2.json()["refresh"] == "not_due"
        assert calls == 1

        # A reader's Refresh asks again though nothing is due. The job takes its slot once for
        # the account, once a page, and once to publish, all through the coordinator's own.
        fixed_clock[0] += timedelta(minutes=2)
        res3 = client.post("/api/plugin/github/releases-refresh", json={"retry": True})
        assert res3.status_code == 202
        retried = _wait_idle(client, RELEASES_ROUTE)
        assert retried["state"] == "current"
        assert retried["last_refresh"]["outcome"] == settled["last_refresh"]["outcome"]
        assert retried["last_refresh"]["at"] > settled["last_refresh"]["at"]

    # Explicit single-flight coalescing test via start_refresh + RefreshCoordinator.
    from metabrowser.mirror_refresh import RefreshCoordinator

    async def check_join() -> None:
        gate = asyncio.Event()
        started_event = asyncio.Event()

        async def slow_refresh(*_args: Any, **_kwargs: Any) -> None:
            started_event.set()
            await gate.wait()

        monkeypatch.setattr(releases, "refresh_repo_releases", slow_refresh)
        coord = RefreshCoordinator()
        repo = ListedRepository(home, SOURCE.slug, "octo", "demo")
        view = ReleasesView(repo, coord, False)
        first = releases.start_refresh(
            view, releases.ReleasesRefreshRequest(retry=True), wanted=True
        )
        await started_event.wait()
        second = releases.start_refresh(
            view, releases.ReleasesRefreshRequest(retry=True), wanted=True
        )
        assert first == "started" and second == "joined"
        gate.set()
        await coord.drain(timeout_s=5.0)

    asyncio.run(check_join())


# ── 5. Rate holds, monotonic observed_at, account switch, reader isolation ───


def test_cross_key_active_rate_hold_blocks_writes_and_names_its_hold(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    reset_later = utc_stamp(FETCHED_AT + timedelta(minutes=30))
    reset_sooner = utc_stamp(FETCHED_AT + timedelta(minutes=5))
    bare_hold = PullRefreshStamp(
        outcome="rate_limited",
        message="rate limited",
        reset_at=reset_later,
        at=STAMP,
        reader=None,
    )
    assert publish_repo_releases(
        repository,
        reader=None,
        blob=None,
        blob_bytes=None,
        revision="",
        stamp=bare_hold,
    )

    # Authenticated success write cannot shadow the active bare "" rate hold!
    later_at = utc_stamp(FETCHED_AT + timedelta(seconds=10))
    blob = RepoReleasesBlob(
        source=repository.source,
        reader=f"gh:{READER}",
        fetched_at=later_at,
        complete=True,
        pages=(ReleasePage(etag='W/"r"', has_next=False, releases=()),),
    )
    assert not publish_repo_releases(
        repository,
        reader=f"gh:{READER}",
        blob=blob,
        blob_bytes=blob.model_dump_json().encode("utf-8"),
        revision=compute_releases_revision(()),
        stamp=PullRefreshStamp(outcome="succeeded", at=later_at, reader=f"gh:{READER}"),
    )

    # Same-key shorter reset_at never shortens an active hold!
    assert not publish_repo_releases(
        repository,
        reader=None,
        blob=None,
        blob_bytes=None,
        revision="",
        stamp=PullRefreshStamp(
            outcome="rate_limited",
            message="shorter",
            reset_at=reset_sooner,
            at=later_at,
            reader=None,
        ),
    )

    # GET names the hold and refresh_wanted refuses even retry=True!
    view = ReleasesView(repository, None, False)
    env = releases_envelope(view)
    assert env["hold"] == {"reason": "rate_limit", "retry_at": reset_later}
    assert not refresh_wanted(repository, retry=True)

    # Shared catalog list_refresh:all rate hold also blocks releases refresh with zero gh calls!
    clear_pulls(repository.home, repository.slug)
    catalog_hold = PullRefreshStamp(
        outcome="rate_limited",
        message="catalog rate limited",
        reset_at=reset_later,
        at=STAMP,
        reader=f"gh:{READER}",
    )
    write_repo_op(
        repository.home, repository.slug, "list_refresh:all", catalog_hold.model_dump_json()
    )
    log_path = _install_gh(tmp_path, monkeypatch, releases_entries())
    assert releases_envelope(view)["hold"] == {"reason": "rate_limit", "retry_at": reset_later}
    assert not refresh_wanted(repository, retry=True)
    asyncio.run(refresh_repo_releases(repository, retry=True))
    assert logged_gh_calls(log_path) == []


def test_account_switch_monotonic_observed_at_corrupted_etags_reader_isolation_and_clear_pulls(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    # 1. Account switch mid-refresh discards payload and records account_changed.
    _install_gh(tmp_path, monkeypatch, releases_entries())
    accounts = iter([READER, ANOTHER_READER])

    async def switching_account() -> str:
        return next(accounts)

    monkeypatch.setattr(releases, "active_account", switching_account)
    asyncio.run(refresh_repo_releases(repository))
    row, blob = read_repo_releases(repository.home, repository.slug, repository.source)
    assert row is not None and blob is None
    assert row.last_refresh.outcome == "account_changed"
    monkeypatch.undo()
    # Re-apply fixed_clock since undo cleared it.
    monkeypatch.setattr(pull_list, "utc_now", lambda: fixed_clock[0])

    # 2. Same-second bare failure never shadows newer authenticated success.
    clear_pulls(repository.home, repository.slug)
    assert publish_repo_releases(
        repository,
        reader=None,
        blob=None,
        blob_bytes=None,
        revision="",
        stamp=PullRefreshStamp(outcome="not_logged_in", message="sign in", at=STAMP, reader=None),
    )
    rev_a = _seed_releases(
        repository, _sample_rest_releases(4), reader=f"gh:{READER}", fetched_at=STAMP
    )
    row_a, blob_a = read_repo_releases(repository.home, repository.slug, repository.source)
    assert row_a is not None and blob_a is not None
    assert row_a.reader == f"gh:{READER}" and row_a.revision == rev_a

    # 3. Monotonic observed_at rejects older write.
    later = utc_stamp(FETCHED_AT + timedelta(seconds=60))
    rev_later = _seed_releases(
        repository, _sample_rest_releases(5), reader=f"gh:{READER}", fetched_at=later
    )
    older_blob = RepoReleasesBlob(
        source=repository.source,
        reader=f"gh:{READER}",
        fetched_at=STAMP,
        complete=True,
        pages=(ReleasePage(etag=None, has_next=False, releases=()),),
    )
    assert not publish_repo_releases(
        repository,
        reader=f"gh:{READER}",
        blob=older_blob,
        blob_bytes=older_blob.model_dump_json().encode("utf-8"),
        revision="older",
        stamp=PullRefreshStamp(outcome="succeeded", at=STAMP, reader=f"gh:{READER}"),
    )
    kept_row, _ = read_repo_releases(repository.home, repository.slug, repository.source)
    assert kept_row is not None and kept_row.revision == rev_later

    # 4. Reader isolation: Account B failure never leaks Account A's releases or repo_metadata!
    _seed_metadata_preview(repository, reader=f"gh:{READER}", total_count=5)
    t_b = utc_stamp(FETCHED_AT + timedelta(seconds=90))
    assert publish_repo_releases(
        repository,
        reader=f"gh:{ANOTHER_READER}",
        blob=None,
        blob_bytes=None,
        revision="",
        stamp=PullRefreshStamp(
            outcome="not_found_or_private",
            message="private",
            at=t_b,
            reader=f"gh:{ANOTHER_READER}",
        ),
    )
    view = ReleasesView(repository, None, False)
    env_b = releases_envelope(view)
    assert env_b["state"] == "absent"
    assert env_b["reason"] == "not_found_or_private"
    assert env_b["rows"] == []
    assert env_b["reader"] is None

    # 5. clear_pulls wipes catalog.sqlite3, blobs/, and _UNWRITTEN.
    releases._UNWRITTEN.remember(  # pyright: ignore[reportPrivateUsage]
        repository, PullRefreshStamp(outcome="network_error", at=t_b, reader=f"gh:{READER}")
    )
    cleared = clear_pulls(repository.home, repository.slug)
    assert cleared >= 1
    assert read_repo_releases(repository.home, repository.slug, repository.source) == (None, None)
    assert releases.last_refresh(repository.home, repository.source) is None


# ── 6. XSS URL/avatar sanitization on read, spilled notes >10, multi-owner GC ─


@needs_git
def test_xss_url_avatar_sanitization_spilled_notes_beyond_10_and_multi_owner_pruning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    checkout = tmp_path / "checkout"
    _init_git_repo_with_plain_tags(checkout)
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)

    # 15 releases: release #15 (top) and release #1 (beyond top-10 preview) both have spilled notes;
    # release #1's spilled body also includes HOSTILE_COMMENT!
    items = _sample_rest_releases(15, spilled_indices=frozenset({15}))
    items[-1]["body"] = f"## Release 1\n\n{HOSTILE_COMMENT}\n" + (
        "- Beyond top-10 spilled note bullet.\n" * 140
    )
    items[0]["html_url"] = "javascript:alert(1)"
    items[0]["author"]["avatar_url"] = "https://evil.example/tracker.png"
    assert len(items[-1]["body"].encode("utf-8")) > REPO_METADATA_INLINE_RELEASE_NOTES_BYTES

    with _serve(checkout, home, monkeypatch) as client:
        assert client.get(RELEASES_ROUTE).status_code == 200
        from metabrowser.builtin_plugins.github.pull_list_route import served_repository

        served_repo = served_repository(app)
        assert served_repo is not None

        _seed_releases(served_repo, items)
        # Seed repo_metadata with ONLY the top 10 releases (so #1 is NOT in repo_metadata!).
        _seed_metadata_preview(served_repo, total_count=15, preview_items=items[:10])

        # Verify repo_metadata-refresh did NOT prune release #1's spilled notes!
        r_md = client.get("/api/plugin/github/release-markdown?id=RE_kwDOrel0001")
        assert r_md.status_code == 200, r_md.text
        md_body = r_md.json()
        assert md_body["release_id"] == "RE_kwDOrel0001"
        assert md_body["tag_name"] == "v1.1.0"
        assert md_body["truncated"] is False
        assert "Beyond top-10 spilled note bullet." in md_body["html"]
        assert allowlist_violations(md_body["html"], pr_text=True) == []
        assert "<script" not in md_body["html"].lower()

        # Verify release #15 (owned by BOTH repo_metadata AND repo_releases) survives if dropped from releases!
        fixed_clock[0] = FETCHED_AT + timedelta(seconds=30)
        _seed_releases(
            served_repo,
            items[1:],  # drop #15 from repo_releases while repo_metadata still references #15!
            fetched_at=utc_stamp(fixed_clock[0]),
        )
        still_owned = read_release_notes(
            served_repo.home, served_repo.slug, "release-RE_kwDOrel0015", reader=f"gh:{READER}"
        )
        assert still_owned is not None and "Spilled release detail line." in still_owned.description

        # Now drop #1 from repo_releases (its ONLY owner) -> its blob_meta row IS pruned!
        fixed_clock[0] = FETCHED_AT + timedelta(seconds=60)
        _seed_releases(
            served_repo,
            items[1:-1],  # drops #1 as well
            fetched_at=utc_stamp(fixed_clock[0]),
        )
        assert (
            read_release_notes(
                served_repo.home, served_repo.slug, "release-RE_kwDOrel0001", reader=f"gh:{READER}"
            )
            is None
        )

        # Verify write-time AND read-time URL/avatar XSS stripping (even if Tier 2 blob is poisoned!).
        _seed_releases(served_repo, items, fetched_at=utc_stamp(FETCHED_AT + timedelta(seconds=90)))
        r_clean = client.get(f"{RELEASES_ROUTE}?limit=2")
        assert r_clean.status_code == 200
        wire = json.dumps(r_clean.json())
        assert "javascript:" not in wire
        assert "evil.example" not in wire
        assert r_clean.json()["rows"][0]["url"] is None
        assert r_clean.json()["rows"][0]["href"] == "/view/"
        assert r_clean.json()["rows"][0]["actor"]["avatar_url"] is None

        # Poison the Tier 2 repo_releases blob on disk directly (updating SHA-256 in blob_meta) and verify read-time sanitization!
        import hashlib

        store = catalog_blob_store(served_repo.home, served_repo.slug)
        meta = store.read_meta(REPO_RELEASES_BLOB_KIND, f"gh:{READER}")
        assert meta is not None
        blob_file = served_repo.home / blob_relative_path(
            source_pulls_blobs(served_repo.slug), meta.blob_sha256
        )
        poisoned = json.loads(blob_file.read_text(encoding="utf-8"))
        poisoned["pages"][0]["releases"][1]["url"] = "javascript:alert(9)"
        poisoned["pages"][0]["releases"][1]["href"] = "data:text/html,<script>"
        poisoned["pages"][0]["releases"][1]["actor"]["avatar_url"] = "javascript:alert(10)"
        poisoned_bytes = json.dumps(poisoned).encode("utf-8")
        new_sha = hashlib.sha256(poisoned_bytes).hexdigest()
        new_rel = blob_relative_path(source_pulls_blobs(served_repo.slug), new_sha)
        new_path = served_repo.home / new_rel
        new_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        new_path.write_bytes(poisoned_bytes)
        new_path.chmod(0o600)
        db_path = _catalog_db_path(served_repo)
        LOCAL_SQLITE_POOL.close_database(
            served_repo.home, f"sources/{served_repo.slug}/pulls/catalog.sqlite3"
        )
        with contextlib.closing(sqlite3.connect(db_path)) as db, db:
            db.execute(
                "UPDATE blob_meta SET blob_sha256 = ?, byte_size = ? "
                "WHERE kind = ? AND entity_key = ?",
                (new_sha, len(poisoned_bytes), REPO_RELEASES_BLOB_KIND, f"gh:{READER}"),
            )

        r_poisoned = client.get(f"{RELEASES_ROUTE}?limit=2")
        assert r_poisoned.status_code == 200
        row1_wire = r_poisoned.json()["rows"][1]
        assert row1_wire["url"] is None
        assert row1_wire["href"] == "/view/"
        assert row1_wire["actor"]["avatar_url"] is None


def test_parse_helpers_and_utf8_storage() -> None:
    assert parse_releases_query({}) == ReleasesQuery(after=None, limit=REPO_RELEASES_DEFAULT_LIMIT)
    gen = "0123456789abcdef"
    cur = format_releases_cursor(gen, 20)
    assert parse_releases_cursor(cur) == (gen, 20)
    assert parse_releases_query({"after": cur, "limit": "50"}) == ReleasesQuery(after=cur, limit=50)
    assert releases_refresh_request({"retry": True, "speculative": False}).retry is True

    with pytest.raises(ReleasesRequestError):
        parse_releases_cursor("bad")
    with pytest.raises(ReleasesRequestError):
        parse_releases_query({"limit": "0"})
    with pytest.raises(StaleReleasesCursorError):
        raise StaleReleasesCursorError("stale")

    # REST release without node_id falls back cleanly to numeric id; non-ASCII UTF-8 preserved.
    spilled: dict[str, bytes] = {}
    parsed = parse_rest_release(
        {
            "id": 98765,
            "tag_name": "v2.0.0-日本語",
            "name": "Релиз 🚀 2.0",
            "draft": False,
            "prerelease": True,
            "published_at": "2026-09-16T15:00:00Z",
            "html_url": f"{CANONICAL}/releases/tag/v2.0.0",
            "body": "Подробности релиза 日本語.",
            "author": {"login": "dependabot[bot]", "type": "Bot"},
        },
        spilled=spilled,
    )
    assert parsed is not None
    assert parsed.id == "98765"
    assert parsed.title == "Релиз 🚀 2.0"
    assert parsed.is_prerelease is True
    assert parsed.actor is not None and parsed.actor.is_bot is True


def test_unwritten_metadata_failure_for_another_account_never_leaks_preview_releases(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    """A4: Account B's unwritten failure on a read-only cache never leaks Account A's preview."""
    sample = _sample_rest_releases(15, spilled_indices=frozenset())
    _seed_metadata_preview(
        repository,
        reader=f"gh:{READER}",
        total_count=15,
        preview_items=sample[:10],
    )
    view = ReleasesView(repository, None, False)
    before = releases_envelope(view)
    assert before["backing"] == "repo_metadata"
    assert before["reader"] == f"gh:{READER}"
    assert len(before["rows"]) == 10

    try:
        # Simulate Account B recording an unwritten failure on a read-only cache (both same-second
        # and later timestamps) while Account A's persisted repo_metadata row still has a non-None
        # durable stamp.
        for delta_s in (0, 30):
            fail_at = utc_stamp(FETCHED_AT + timedelta(seconds=delta_s))
            repo_metadata._UNWRITTEN.remember(  # pyright: ignore[reportPrivateUsage]
                repository,
                PullRefreshStamp(
                    outcome="not_found_or_private",
                    message="private",
                    at=fail_at,
                    reader=f"gh:{ANOTHER_READER}",
                ),
            )
            env = releases_envelope(view)
            assert env["state"] == "absent"
            assert env["backing"] == "none"
            assert env["rows"] == []
            assert env["reader"] is None

            md_env = repo_metadata.repo_metadata_envelope(
                repo_metadata.RepoMetadataView(repository, None, False)
            )
            assert md_env["state"] == "absent"
            assert md_env["releases"] == []

            status_code, _md_body, _md_etag = asyncio.run(
                activity.render_release_markdown(repository, sample[0]["node_id"])
            )
            assert status_code == 404
    finally:
        repo_metadata.forget()

    # Also exercise the full POSIX read-only cache refresh_repo_metadata path end-to-end.
    if os.name == "posix":
        pulls_dir = repository.home / source_pulls_directory(repository.slug)
        db_path = _catalog_db_path(repository)
        LOCAL_SQLITE_POOL.close_database(
            repository.home, f"sources/{repository.slug}/pulls/catalog.sqlite3"
        )
        pull_catalog.clear_warm_overlay()
        _install_gh(
            tmp_path,
            monkeypatch,
            {
                "graphql:repo-metadata": ok(
                    "graphql:repo-metadata",
                    {"data": {"viewer": {"login": ANOTHER_READER}, "repository": None}},
                )
            },
            login=ANOTHER_READER,
        )
        fixed_clock[0] = FETCHED_AT + timedelta(seconds=60)
        db_path.chmod(0o400)
        pulls_dir.chmod(0o500)
        try:
            asyncio.run(repo_metadata.refresh_repo_metadata(repository, retry=True))
            env_ro = releases_envelope(view)
            assert env_ro["state"] == "absent"
            assert env_ro["backing"] == "none"
            assert env_ro["rows"] == []
            assert env_ro["reader"] is None
        finally:
            repo_metadata.forget()
            pulls_dir.chmod(stat.S_IRWXU)
            db_path.chmod(0o600)


def test_repo_metadata_publish_skips_redundant_updates_for_releases_only_spilled_notes(
    repository: ListedRepository,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    """A6: ``publish_repo_metadata`` must not rewrite ``blob_meta`` for ``repo_releases``-only notes."""
    items = _sample_rest_releases(15, spilled_indices=frozenset({1}))
    _seed_releases(repository, items)
    # Seed repo_metadata once with top-10 preview (none spilled); release #1 is owned ONLY by repo_releases.
    _seed_metadata_preview(repository, total_count=15, preview_items=items[:10])

    scoped_rel1 = release_notes_entity_key(f"gh:{READER}", "release-RE_kwDOrel0001")
    executed_sql: list[str] = []
    real_write_tx = repo_metadata.catalog_write_tx

    def traced_write_tx(home: Path, slug: str, fn: Any, **kwargs: Any) -> Any:
        def wrapped(db: sqlite3.Connection) -> Any:
            db.set_trace_callback(executed_sql.append)
            try:
                return fn(db)
            finally:
                db.set_trace_callback(None)

        return real_write_tx(home, slug, wrapped, **kwargs)

    monkeypatch.setattr(repo_metadata, "catalog_write_tx", traced_write_tx)

    fixed_clock[0] = FETCHED_AT + timedelta(seconds=60)
    data = repo_metadata_data()
    data["repository"]["releases"] = {"totalCount": 15, "nodes": []}
    data["repository"]["latestRelease"] = None
    payload, rev, spilled = parse_repo_pulse_meta(
        data, expected_login=READER, fetched_at=utc_stamp(fixed_clock[0])
    )
    assert publish_repo_metadata(
        repository,
        reader=f"gh:{READER}",
        payload=payload,
        revision=rev,
        stamp=PullRefreshStamp(
            outcome="succeeded", at=utc_stamp(fixed_clock[0]), reader=f"gh:{READER}"
        ),
        spilled_notes=spilled,
    )

    blob_meta_updates = [
        sql for sql in executed_sql if "UPDATE blob_meta" in sql and scoped_rel1 in sql
    ]
    assert blob_meta_updates == []
    still_there = read_release_notes(
        repository.home, repository.slug, "release-RE_kwDOrel0001", reader=f"gh:{READER}"
    )
    assert still_there is not None and "Spilled release detail line." in still_there.description


@needs_git
def test_releases_single_account_check_speculative_budget_and_route_memo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    checkout = tmp_path / "checkout"
    _init_git_repo_with_plain_tags(checkout)
    home = tmp_path / "home"
    build_empty_home(home)
    log_path = _install_gh(tmp_path, monkeypatch, releases_entries())

    with _serve(checkout, home, monkeypatch) as client:
        # 1. Speculative POST respects SPECULATIVE_CORE_PER_HOUR while interactive POST starts.
        gh_budget.note_account(READER)
        with gh_budget.speculative():
            gh_budget.spent(gh_budget.SPECULATIVE_CORE_PER_HOUR, now=fixed_clock[0])

        spec = client.post("/api/plugin/github/releases-refresh", json={"speculative": True})
        assert spec.status_code == 200
        assert spec.json()["refresh"] == "not_due"

        started = client.post("/api/plugin/github/releases-refresh", json={})
        assert started.status_code == 202
        assert started.json()["refresh"] == "started"
        settled = _wait_idle(client, RELEASES_ROUTE)
        assert settled["state"] == "current"

        # Pre-fetch + post-fetch share one `gh api user` call within ACCOUNT_VERIFY_TTL_S.
        user_calls = [call for call in logged_gh_calls(log_path) if call.startswith("gh api user")]
        assert len(user_calls) == 1

        # 2. GET /api/plugin/github/releases memoizes 200 and 304 without re-reading SQLite/blobs.
        snap_calls = 0
        real_read = releases.read_releases_snapshot

        def counted_read(*args: Any, **kwargs: Any) -> Any:
            nonlocal snap_calls
            snap_calls += 1
            return real_read(*args, **kwargs)

        monkeypatch.setattr(releases, "read_releases_snapshot", counted_read)
        releases.forget()

        r1 = client.get(f"{RELEASES_ROUTE}?limit=10")
        assert r1.status_code == 200
        etag1 = r1.headers["etag"]
        assert snap_calls == 1

        r304 = client.get(f"{RELEASES_ROUTE}?limit=10", headers={"If-None-Match": etag1})
        assert r304.status_code == 304
        assert snap_calls == 1

        r2 = client.get(f"{RELEASES_ROUTE}?limit=10")
        assert r2.status_code == 200
        assert r2.headers["etag"] == etag1
        assert snap_calls == 1

        # 3. Advancing past REPO_RELEASES_FRESH_FOR_S invalidates the memo cleanly.
        fixed_clock[0] = FETCHED_AT + timedelta(seconds=REPO_RELEASES_FRESH_FOR_S + 10)
        r_stale = client.get(f"{RELEASES_ROUTE}?limit=10", headers={"If-None-Match": etag1})
        assert r_stale.status_code == 200
        assert r_stale.json()["state"] == "stale"
        assert r_stale.headers["etag"] != etag1
        assert snap_calls == 2


@needs_git
def test_releases_absent_catalog_unwritten_rate_hold_expiry_and_freshness_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_clock: list[Any],
) -> None:
    """A3 + A7: Unwritten rate-limit holds on an absent catalog invalidate immediately on expiry."""
    checkout = tmp_path / "checkout"
    _init_git_repo_with_plain_tags(checkout)
    home = tmp_path / "home"
    build_empty_home(home)
    _install_gh(tmp_path, monkeypatch, releases_entries())

    with _serve(checkout, home, monkeypatch) as client:
        # Warm repository resolution while catalog.sqlite3 does NOT exist yet.
        assert client.get(RELEASES_ROUTE).status_code == 200
        from metabrowser.builtin_plugins.github.pull_list_route import served_repository
        from metabrowser.cache.paths import source_pulls_catalog

        repo = served_repository(app)
        assert repo is not None
        assert not (repo.home / source_pulls_catalog(repo.slug)).exists()

        reset_at = utc_stamp(FETCHED_AT + timedelta(seconds=120))
        releases._UNWRITTEN.remember(
            repo,
            PullRefreshStamp(
                outcome="rate_limited",
                at=utc_stamp(FETCHED_AT),
                reader=f"gh:{READER}",
                reset_at=reset_at,
                message="rate limited",
            ),
        )

        r_held = client.get(RELEASES_ROUTE)
        assert r_held.status_code == 200
        assert r_held.json()["hold"] == {"reason": "rate_limit", "retry_at": reset_at}
        etag_held = r_held.headers["etag"]

        # While still held, conditional GET returns 304.
        assert client.get(RELEASES_ROUTE, headers={"If-None-Match": etag_held}).status_code == 304

        # Once clock passes reset_at, conditional GET MUST return 200 without the rate limit!
        fixed_clock[0] = FETCHED_AT + timedelta(seconds=180)
        r_expired = client.get(RELEASES_ROUTE, headers={"If-None-Match": etag_held})
        assert r_expired.status_code == 200
        assert (r_expired.json()["hold"] or {}).get("reason") != "rate_limit"
        assert r_expired.headers["etag"] != etag_held
