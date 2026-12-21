"""Route, integration, and concurrency tests for ``GET /api/updates`` and ``/api/updates/item``."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser import home as home_module
from metabrowser import paths_safe
from metabrowser.commit_ids import short_commit
from metabrowser.git import repo as git_repo
from metabrowser.git.history import clear_kept_scopes
from metabrowser.git.process import repository_store_target
from metabrowser.git.pulse import contributor_id_for
from metabrowser.git.ref_state import clear_ref_state_cache
from metabrowser.git.route_memo import GIT_ANSWERS
from metabrowser.git.tree_source import git_revision_subject
from metabrowser.home import METABROWSER_CACHE_DIR_ENV
from metabrowser.objects.common import Actor, ObjectHeader, Reference, format_utc_timestamp
from metabrowser.server import app
from metabrowser.source import attach_subject, reset_source_session
from metabrowser.updates.composer import compose_updates
from metabrowser.updates.models import SourceCoverage, UpdatesScope, UpdatesWindow
from metabrowser.updates.registry import (
    UpdateChange,
    UpdateSource,
    UpdateSourceRequest,
    UpdateSourceResult,
    clear_registered_update_sources,
    register_update_source,
    register_update_source_provider,
)
from tests.required_tools import needs_git

pytestmark = needs_git

_PINNING = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
)
NOW_S = 1_735_689_600  # 2025-01-01T00:00:00Z


def _git(
    cwd: Path,
    *args: str,
    author_name: str = "Alice",
    author_email: str = "alice@example.com",
    when: str = "2024-12-20T12:00:00Z",
    committer_when: str | None = None,
) -> str:
    env = {name: value for name, value in os.environ.items() if name not in _PINNING}
    env.update(
        {
            "GIT_AUTHOR_NAME": author_name,
            "GIT_AUTHOR_EMAIL": author_email,
            "GIT_COMMITTER_NAME": author_name,
            "GIT_COMMITTER_EMAIL": author_email,
            "GIT_AUTHOR_DATE": when,
            "GIT_COMMITTER_DATE": when if committer_when is None else committer_when,
            "GIT_CONFIG_GLOBAL": str(cwd / ".gitconfig-absent"),
            "GIT_CONFIG_SYSTEM": str(cwd / ".gitconfig-absent"),
        }
    )
    result = subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, env=env
    )
    return result.stdout.decode().strip()


def _commit(
    root: Path,
    filename: str,
    content: str,
    message: str,
    *,
    author_name: str = "Alice",
    author_email: str = "alice@example.com",
    when: str = "2024-12-20T12:00:00Z",
    committer_when: str | None = None,
) -> str:
    path = root / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    _git(root, "add", filename)
    _git(
        root,
        "commit",
        "-qm",
        message,
        author_name=author_name,
        author_email=author_email,
        when=when,
        committer_when=committer_when,
    )
    return _git(root, "rev-parse", "HEAD")


def _make_sample_repo(root: Path) -> dict[str, str]:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "--initial-branch=main", ".")
    c1 = _commit(
        root,
        "README.md",
        "# Demo\n",
        "initial commit",
        author_name="Alice",
        author_email="alice@example.com",
        when="2024-11-15T10:00:00Z",
    )
    c2 = _commit(
        root,
        "app.py",
        "x = 1\n",
        "add app (#12)",
        author_name="Bob",
        author_email="bob@example.com",
        when="2024-12-10T11:00:00Z",
        committer_when="2024-12-10T12:00:00Z",
    )
    _git(root, "checkout", "-q", "-b", "feature")
    c_feat = _commit(
        root,
        "feature.txt",
        "side\n",
        "feature work",
        author_name="Alice",
        author_email="alice@example.com",
        when="2024-12-20T15:00:00Z",
    )
    _git(root, "checkout", "-q", "main")
    c3 = _commit(
        root,
        "deps.txt",
        "pkg==1.0\n",
        "bump deps",
        author_name="dependabot[bot]",
        author_email="49699333+dependabot[bot]@users.noreply.github.com",
        when="2024-12-28T09:00:00Z",
    )
    _git(
        root,
        "tag",
        "-a",
        "v1.0.0",
        "-m",
        "Release v1.0.0",
        author_name="Alice",
        author_email="alice@example.com",
        when="2024-12-28T09:30:00Z",
    )
    return {"c1": c1, "c2": c2, "c_feat": c_feat, "c3": c3}


@pytest.fixture(autouse=True)
def clean_state() -> Generator[None, None, None]:
    clear_registered_update_sources()
    GIT_ANSWERS.clear()
    clear_ref_state_cache()
    clear_kept_scopes()
    git_repo.clear_repo_cache()
    reset_source_session()
    yield
    clear_registered_update_sources()
    GIT_ANSWERS.clear()
    clear_ref_state_cache()
    clear_kept_scopes()
    git_repo.clear_repo_cache()
    reset_source_session()


# ── Plain folder & unborn repository ────────────────────────────────────────


def test_plain_folder_returns_empty_unsupported_and_never_touches_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    (folder / "notes.txt").write_text("hello\n", encoding="utf-8")
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(tmp_path / "cache-must-not-exist"))

    def _forbid(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("plain folder /api/updates must never call application cache")

    for attr in ("cache_dir", "ensure_private_dir", "open_private_file"):
        if hasattr(home_module, attr):
            monkeypatch.setattr(home_module, attr, _forbid)

    paths_safe._set_root_dir(folder)
    client = TestClient(app)

    res = client.get("/api/updates", params={"now": str(NOW_S)})
    assert res.status_code == 200
    assert "ETag" in res.headers
    body = res.json()
    assert body["is_repo"] is False
    assert body["rows"] == []
    assert body["next_after"] is None
    assert body["complete"] is True
    assert body["truncated"] is False
    assert body["counts_by_kind"] == {}
    assert [s["id"] for s in body["sources"]] == ["commits", "refs"]
    assert all(s["state"] == "unsupported" and s["reason"] == "not_a_repo" for s in body["sources"])
    assert not (tmp_path / "cache-must-not-exist").exists()

    # Conditional 304 works on plain folders too.
    not_mod = client.get(
        "/api/updates",
        params={"now": str(NOW_S)},
        headers={"If-None-Match": res.headers["ETag"]},
    )
    assert not_mod.status_code == 304

    # /api/updates/item returns 404 cleanly without touching cache.
    missing = client.get(
        "/api/updates/item", params={"type": "event", "id": "commit/abc@2025-01-01T00:00:00Z"}
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "update_item_not_found"


def test_unborn_repo_returns_ready_empty_updates(tmp_path: Path) -> None:
    unborn = tmp_path / "unborn"
    unborn.mkdir()
    _git(unborn, "init", "-q", "--initial-branch=main", ".")
    paths_safe._set_root_dir(unborn)
    client = TestClient(app)

    res = client.get("/api/updates", params={"now": str(NOW_S)})
    assert res.status_code == 200
    body = res.json()
    assert body["is_repo"] is True
    assert body["rows"] == []
    assert body["complete"] is True
    assert all(s["state"] == "ready" for s in body["sources"])


# ── Local Git checkout: windows, scope, bucket, counts_by_kind, actor ───────


def test_local_git_checkout_filters_counts_buckets_and_hides_emails(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    oids = _make_sample_repo(repo)
    paths_safe._set_root_dir(repo)
    client = TestClient(app)

    # Default window=30d, scope=default excludes c1 (Nov 15) and c_feat (feature branch commit),
    # while including c2, c3, tag v1.0.0, and fallback non-default branch ref-moved (feature).
    res = client.get(
        "/api/updates", params={"window": "30d", "scope": "default", "now": str(NOW_S)}
    )
    assert res.status_code == 200
    body = res.json()
    assert body["is_repo"] is True
    assert body["complete"] is True
    assert body["truncated"] is False
    # Zero raw emails anywhere on the wire.
    raw_json = json.dumps(body)
    assert "alice@example.com" not in raw_json
    assert "bob@example.com" not in raw_json
    assert "noreply.github.com" not in raw_json

    assert body["counts_by_kind"] == {"commit": 2, "ref-moved": 1, "tag-created": 1}
    kinds_in_order = [r["kind"] for r in body["rows"]]
    assert kinds_in_order == ["tag-created", "commit", "ref-moved", "commit"]

    # Commit timestamps use committed_at and preserve authored_at in detail.
    c2_row = next(r for r in body["rows"] if r["subject"]["id"] == oids["c2"])
    assert c2_row["updated_at"] == "2024-12-10T12:00:00Z"
    assert c2_row["detail"]["authored_at"] == "2024-12-10T11:00:00Z"
    assert c2_row["detail"]["short_id"] == short_commit(oids["c2"])
    assert c2_row["actor"]["contributor_id"] == contributor_id_for("Bob", "bob@example.com")

    # Pre-kind counts_by_kind stays exact even when filtered by ?kinds=tag-created.
    tag_only = client.get(
        "/api/updates",
        params={"window": "30d", "scope": "default", "kinds": "tag-created", "now": str(NOW_S)},
    ).json()
    assert len(tag_only["rows"]) == 1
    assert tag_only["rows"][0]["kind"] == "tag-created"
    assert tag_only["counts_by_kind"] == {"commit": 2, "ref-moved": 1, "tag-created": 1}

    # scope=all & window=all brings in both c1 and c_feat commits.
    all_body = client.get(
        "/api/updates",
        params={"window": "all", "scope": "all", "now": str(NOW_S)},
    ).json()
    assert all_body["counts_by_kind"] == {"commit": 4, "ref-moved": 1, "tag-created": 1}

    # actor=git:<12-hex> matches Bob's commit only.
    bob_id = contributor_id_for("Bob", "bob@example.com")
    bob_body = client.get(
        "/api/updates",
        params={"window": "all", "scope": "all", "actor": bob_id, "now": str(NOW_S)},
    ).json()
    assert len(bob_body["rows"]) == 1
    assert bob_body["rows"][0]["subject"]["id"] == oids["c2"]
    assert bob_body["counts_by_kind"] == {"commit": 1}

    # Half-open [bucket_start, bucket_end) does NOT double-count boundary second.
    # c2 landed at 2024-12-10T12:00:00Z; bucket ending at 12:00:00Z excludes it,
    # while adjacent bucket starting at 12:00:00Z includes it.
    before_bucket = client.get(
        "/api/updates",
        params={
            "bucket_start": "2024-12-10T00:00:00Z",
            "bucket_end": "2024-12-10T12:00:00Z",
            "now": str(NOW_S),
        },
    ).json()
    assert before_bucket["rows"] == []
    assert before_bucket["bucket"] == {
        "start": "2024-12-10T00:00:00Z",
        "end": "2024-12-10T12:00:00Z",
    }

    at_bucket = client.get(
        "/api/updates",
        params={
            "bucket_start": "2024-12-10T12:00:00Z",
            "bucket_end": "2024-12-11T00:00:00Z",
            "now": str(NOW_S),
        },
    ).json()
    assert [r["subject"]["id"] for r in at_bucket["rows"]] == [oids["c2"]]


# ── Bare RepositoryStoreTarget mirror & SourcePinGuard ──────────────────────


def test_bare_repository_store_target_and_source_pin_guard(tmp_path: Path) -> None:
    work = tmp_path / "work"
    oids = _make_sample_repo(work)
    bare = tmp_path / "mirror.git"
    subprocess.run(["git", "clone", "--bare", "-q", str(work), str(bare)], check=True)

    target = repository_store_target(git_dir=bare)

    async def _pin() -> Any:
        pinned = await git_revision_subject(
            target=target,
            commit_oid=oids["c3"],
            store_identity="test-mirror",
            ref="refs/heads/main",
        )
        await pinned.aclose()
        return pinned

    subject = asyncio.run(_pin())
    attach_subject(subject)
    client = TestClient(app)

    res = client.get(
        "/api/updates",
        params={"window": "all", "scope": "all", "now": str(NOW_S)},
        headers={"X-Metabrowser-Pin": oids["c3"]},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["is_repo"] is True
    assert body["counts_by_kind"]["commit"] == 4
    assert body["counts_by_kind"]["tag-created"] == 1
    assert body["counts_by_kind"]["ref-moved"] == 1

    # Stale pin header is rejected by SourcePinGuard with 409 pin_changed.
    stale_pin = client.get(
        "/api/updates",
        params={"window": "all", "now": str(NOW_S)},
        headers={"X-Metabrowser-Pin": oids["c1"]},
    )
    assert stale_pin.status_code == 409
    assert stale_pin.json()["code"] == "pin_changed"


# ── Shallow clone honesty ───────────────────────────────────────────────────


def test_shallow_clone_reports_honest_covers_since(tmp_path: Path) -> None:
    origin = tmp_path / "origin"
    _make_sample_repo(origin)
    shallow = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "--depth=1", "-q", f"file://{origin}", str(shallow)],
        check=True,
    )
    paths_safe._set_root_dir(shallow)
    client = TestClient(app)

    res = client.get("/api/updates", params={"window": "all", "now": str(NOW_S)})
    assert res.status_code == 200
    body = res.json()
    commits_cov = next(s for s in body["sources"] if s["id"] == "commits")
    assert commits_cov["state"] == "ready"
    assert commits_cov["reason"] == "shallow"
    assert commits_cov["covers_since"] == "2024-12-28T09:00:00Z"


# ── Pagination, 400 errors, 409 stale cursor, ETag/304, /api/updates/item ──


def test_pagination_etag_stale_cursor_and_item_resolution(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    oids = _make_sample_repo(repo)
    paths_safe._set_root_dir(repo)
    client = TestClient(app)

    # Full unpaged feed.
    full_res = client.get(
        "/api/updates",
        params={"window": "all", "scope": "all", "now": str(NOW_S)},
    )
    assert full_res.status_code == 200
    full = full_res.json()
    etag1 = full_res.headers["ETag"]

    # Repeat returns 304 Not Modified.
    res_304 = client.get(
        "/api/updates",
        params={"window": "all", "scope": "all", "now": str(NOW_S)},
        headers={"If-None-Match": etag1},
    )
    assert res_304.status_code == 304

    # Page through limit=2 and verify exact reconstruction.
    paged_rows: list[dict[str, Any]] = []
    after: str | None = None
    first_cursor: str | None = None
    while True:
        params: dict[str, str] = {
            "window": "all",
            "scope": "all",
            "limit": "2",
            "now": str(NOW_S),
        }
        if after is not None:
            params["after"] = after
        page = client.get("/api/updates", params=params).json()
        paged_rows.extend(page["rows"])
        after = page["next_after"]
        if first_cursor is None and after is not None:
            first_cursor = after
        if after is None:
            break
    assert paged_rows == full["rows"]
    assert first_cursor is not None

    # /api/updates/item resolves an event with ETag/304 support.
    first_row = full["rows"][0]
    item_res = client.get(
        "/api/updates/item",
        params={"type": first_row["type"], "id": first_row["id"], "now": str(NOW_S)},
    )
    assert item_res.status_code == 200
    assert item_res.json()["item"] == first_row
    item_304 = client.get(
        "/api/updates/item",
        params={"type": first_row["type"], "id": first_row["id"], "now": str(NOW_S)},
        headers={"If-None-Match": item_res.headers["ETag"]},
    )
    assert item_304.status_code == 304

    # Landing a new commit invalidates generation -> 409 updates_stale on prior cursor.
    _commit(repo, "extra.txt", "new\n", "new commit", when="2024-12-29T10:00:00Z")
    clear_ref_state_cache()
    git_repo.clear_repo_cache()
    stale_res = client.get(
        "/api/updates",
        params={
            "window": "all",
            "scope": "all",
            "limit": "2",
            "after": first_cursor,
            "now": str(NOW_S),
        },
    )
    assert stale_res.status_code == 409
    assert stale_res.json()["code"] == "updates_stale"

    # ETag changes after new commit too.
    refreshed = client.get(
        "/api/updates",
        params={"window": "all", "scope": "all", "now": str(NOW_S)},
        headers={"If-None-Match": etag1},
    )
    assert refreshed.status_code == 200
    assert refreshed.headers["ETag"] != etag1
    assert any(r["title"] == "new commit" for r in refreshed.json()["rows"])
    assert oids["c3"] in json.dumps(refreshed.json())


@pytest.mark.parametrize(
    ("path", "params", "expected_param"),
    [
        ("/api/updates", {"window": "5y"}, "window"),
        ("/api/updates", {"scope": "weird"}, "scope"),
        ("/api/updates", {"kinds": "NOT_VALID"}, "kinds"),
        ("/api/updates", {"kinds": "unknown-kind"}, "kinds"),
        ("/api/updates", {"sources": "does-not-exist"}, "sources"),
        ("/api/updates", {"after": "not-a-cursor"}, "after"),
        ("/api/updates", {"sync": "maybe"}, "sync"),
        ("/api/updates", {"now": "abc"}, "now"),
        ("/api/updates", {"bucket_start": "2024-12-10T00:00:00Z"}, "bucket_end"),
        ("/api/updates", {"bucket_end": "2024-12-10T00:00:00Z"}, "bucket_start"),
        (
            "/api/updates",
            {"bucket_start": "2024-12-11T00:00:00Z", "bucket_end": "2024-12-10T00:00:00Z"},
            "bucket_start",
        ),
        ("/api/updates/item", {"type": "commit", "id": "x"}, "type"),
        ("/api/updates/item", {"type": "event", "id": ""}, "id"),
    ],
)
def test_invalid_query_parameters_return_400_invalid_param(
    tmp_path: Path, path: str, params: dict[str, str], expected_param: str
) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    paths_safe._set_root_dir(folder)
    client = TestClient(app)

    res = client.get(path, params=params)
    assert res.status_code == 400
    body = res.json()
    assert body["code"] == "invalid_param"
    assert body["param"] == expected_param


# ── Plugin source registration, enrichment, pairing, failure degradation ────


def test_plugin_source_enrichment_pairing_superseding_and_item_summaries(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    oids = _make_sample_repo(repo)
    paths_safe._set_root_dir(repo)
    bob_local_id = contributor_id_for("Bob", "bob@example.com")
    bob_gh_actor = Actor(
        name="Bob Builder",
        login="bobgh",
        avatar_url="https://avatars.githubusercontent.com/u/2?v=4",
        is_bot=False,
        contributor_id="gh:bobgh",
    )

    class _SyntheticPullsSource:
        @property
        def id(self) -> str:
            return "pull-requests"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset({"merged"})

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            del query
            # Pairs via Tier 2 squash-merge subject ` (#12)` with c2 on main!
            merged_at = 1_733_832_015  # 2024-12-10T12:00:15Z (+15s after c2)
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                changes=(
                    UpdateChange(
                        source_id=self.id,
                        subject=Reference(type="pull-request", id="12"),
                        at=merged_at,
                        kind="merged",
                        title="Add app",
                        href="/pull/12",
                        actor=bob_gh_actor,
                        clumping=False,
                        pull_number=12,
                        pull_base_ref="main",
                        detail={"number": 12},
                    ),
                ),
                token="pr-v1",
                actor_map={bob_local_id: bob_gh_actor},
            )

    class _SyntheticGithubActivitySource:
        @property
        def id(self) -> str:
            return "github-activity"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset({"push"})

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            del query
            # Clumped 25-push burst to test members_truncated + /api/updates/item summaries.
            base = 1_735_380_000  # 2024-12-28T10:00:00Z
            changes = tuple(
                UpdateChange(
                    source_id=self.id,
                    subject=Reference(type="ref", id="refs/heads/feature"),
                    at=base + i * 10,
                    kind="push",
                    count_key="pushes",
                    title="Pushed to feature",
                    href=f"/commit/{i + 1:040x}",
                    actor=bob_gh_actor,
                    clumping=True,
                    gap_s=900,
                    member=Reference(type="commit", id=f"{i + 1:040x}"),
                    member_summary=ObjectHeader(
                        type="commit",
                        id=f"{i + 1:040x}",
                        href=f"/commit/{i + 1:040x}",
                        title=f"Push #{i + 1}",
                        updated_at=format_utc_timestamp(base + i * 10),
                        actor=bob_gh_actor,
                    ),
                    tie_key=f"p{i}",
                )
                for i in range(25)
            )
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                changes=changes,
                token="act-v1",
            )

    class _SyntheticProvider:
        async def provide(self, app: Any) -> tuple[UpdateSource, ...]:
            del app
            return (_SyntheticGithubActivitySource(),)

    register_update_source(_SyntheticPullsSource())
    register_update_source_provider("synthetic-activity", _SyntheticProvider())
    client = TestClient(app)

    res = client.get(
        "/api/updates",
        params={"window": "30d", "scope": "default", "now": str(NOW_S)},
    )
    assert res.status_code == 200
    body = res.json()

    # Ready github-activity supersedes fallback local refs ref-moved while keeping tag-created.
    assert "ref-moved" not in body["counts_by_kind"]
    assert body["counts_by_kind"]["tag-created"] == 1
    # c2 was collapsed into pull-request/12/merged via Tier 2 squash-merge pairing!
    assert body["counts_by_kind"]["commit"] == 1  # only c3 remains standalone
    assert body["counts_by_kind"]["merged"] == 1
    assert body["counts_by_kind"]["push"] == 1

    merged_row = next(r for r in body["rows"] if r["type"] == "event" and r["kind"] == "merged")
    assert merged_row["detail"]["merge_commit"] == {"type": "commit", "id": oids["c2"]}

    # Filtering by gh:bobgh, plain bobgh, AND original git:<12-hex> all resolve Bob's rows!
    for actor_param in ("gh:bobgh", "bobgh", bob_local_id):
        filtered = client.get(
            "/api/updates",
            params={"window": "30d", "scope": "default", "actor": actor_param, "now": str(NOW_S)},
        ).json()
        assert len(filtered["rows"]) == 2

    # Clumped update row bounds members to 20, while /api/updates/item returns all 25 summaries!
    update_row = next(r for r in body["rows"] if r["type"] == "update")
    assert len(update_row["members"]) == 20
    assert update_row["members_truncated"] is True
    item_res = client.get(
        "/api/updates/item",
        params={"type": "update", "id": update_row["id"], "now": str(NOW_S)},
    )
    assert item_res.status_code == 200
    item_body = item_res.json()
    assert item_body["item"]["id"] == update_row["id"]
    assert len(item_body["member_summaries"]) == 25


def test_failed_plugin_source_degrades_honestly_without_bricking_feed(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _make_sample_repo(repo)
    paths_safe._set_root_dir(repo)

    class _BrokenSource:
        @property
        def id(self) -> str:
            return "broken-plugin"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset({"release"})

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            del query
            raise RuntimeError(f"boom inside {repo}/secret-path")

    register_update_source(_BrokenSource())
    client = TestClient(app)

    res = client.get("/api/updates", params={"window": "30d", "now": str(NOW_S)})
    assert res.status_code == 200
    body = res.json()
    assert body["complete"] is False
    assert len(body["rows"]) > 0  # core commits + refs still served!
    broken = next(s for s in body["sources"] if s["id"] == "broken-plugin")
    assert broken == {
        "id": "broken-plugin",
        "state": "failed",
        "covers_since": None,
        "reason": "source_failed",
    }
    assert "secret-path" not in json.dumps(body)


def test_taskgroup_cancellation_cancels_running_sources_cleanly() -> None:
    started = asyncio.Event()
    cancelled = False

    class _SlowSource:
        @property
        def id(self) -> str:
            return "slow"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset({"commit"})

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            nonlocal cancelled
            del query
            started.set()
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                cancelled = True
                raise
            return UpdateSourceResult(coverage=SourceCoverage(id=self.id, state="ready"))

    async def _run() -> None:
        query = UpdateSourceRequest(
            location=None,
            repo_context=None,
            window=UpdatesWindow.d30,
            scope=UpdatesScope.default,
            since_s=NOW_S - 30 * 86400,
            until_s=None,
            now_s=NOW_S,
        )
        task = asyncio.create_task(
            compose_updates(sources=(_SlowSource(),), query=query, is_repo=True)
        )
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(_run())
    assert cancelled is True
