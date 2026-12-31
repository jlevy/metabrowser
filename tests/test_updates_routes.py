"""Route, integration, and concurrency tests for ``GET /api/updates`` and ``/api/updates/item``."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from collections.abc import Generator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser import home as home_module
from metabrowser import paths_safe
from metabrowser.commit_ids import short_commit
from metabrowser.git import process as git_process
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
from metabrowser.updates import routes as updates_routes
from metabrowser.updates import sources as updates_sources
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
from metabrowser.updates.sources import CommitsUpdateSource, RefsUpdateSource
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
    assert body["truncated"] and not body["complete"]
    assert commits_cov["reason"] == "shallow"
    assert commits_cov["covers_since"] == "2024-12-28T09:00:00Z"


# ── Pagination, 400 errors, 409 stale cursor, ETag/304, /api/updates/item ──


def _import_history(repo: Path, history: list[tuple[str, int, str]]) -> None:
    repo.mkdir()
    _git(repo, "init", "-q", "--initial-branch=main")
    stream = "".join(
        f"commit refs/heads/{branch}\nmark :{n}\ncommitter Alice <a@example.org> {ts} +0000\n"
        f"data {len(str(n))}\n{n}\n{edges}\n"
        for n, (branch, ts, edges) in enumerate(history, 1)
    )
    env = {name: value for name, value in os.environ.items() if name not in _PINNING}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    subprocess.run(
        ["git", "-C", str(repo), "fast-import", "--quiet"],
        text=True,
        input=stream,
        check=True,
        capture_output=True,
        env=env,
    )


def _walk_commit_pages(client: TestClient, params: dict[str, str]) -> list[str]:
    query = {"sources": "commits", "window": "all", "now": str(NOW_S), **params}
    output: list[str] = []
    cursors: set[str] = set()
    while True:
        response = client.get("/api/updates", params=query)
        assert response.status_code == 200, response.text
        page = response.json()
        output.extend(row["subject"]["id"] for row in page["rows"])
        if page["next_after"] is None:
            assert page["complete"] and not page["truncated"]
            break
        query["after"] = page["next_after"]
        assert query["after"] not in cursors
        cursors.add(query["after"])
    assert len(set(output)) == len(output)
    return output


@pytest.mark.parametrize("tied", [True, False])
def test_commit_history_matches_rev_list_across_the_default_cap(tmp_path: Path, tied: bool) -> None:
    repo = tmp_path / "history"
    times = (
        [NOW_S - 1] + [NOW_S] * 1001
        if tied
        else [NOW_S, NOW_S + 5000, NOW_S + 1000] + [NOW_S + 5500 + n * 600 for n in range(999)]
    )
    _import_history(repo, [("main", ts, "") for ts in times])
    paths_safe._set_root_dir(repo)
    revisions = _git(repo, "rev-list", "--timestamp", "HEAD").splitlines()
    expected = [line.split()[1] for line in sorted(revisions, reverse=True)]
    ids = _walk_commit_pages(TestClient(app), {"limit": "200"})
    assert set(ids) == set(expected)
    assert ids == expected


def test_skewed_merge_walk_obeys_window_and_half_open_bucket_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A date cutoff that prunes on the old tip loses the newer parent below it.
    repo = tmp_path / "skew"
    first = NOW_S - 86400
    _import_history(
        repo,
        [
            ("main", first - 20, ""),
            ("main", first, ""),
            ("side", first + 2, "from :1\n"),
            ("side", NOW_S, ""),
            ("main", first - 5, ""),
            ("main", first - 1, "merge :4\n"),
            ("other", NOW_S + 1, "from :3\n"),
        ],
    )
    monkeypatch.setattr(
        updates_routes, "core_update_sources", lambda: (CommitsUpdateSource(commits_cap=1),)
    )
    paths_safe._set_root_dir(repo)
    client = TestClient(app)
    for scope in ("default", "all"):
        tip = "--all" if scope == "all" else "HEAD"
        history = sorted(_git(repo, "rev-list", "--timestamp", tip).splitlines(), reverse=True)
        for filters, start, end in (
            ({}, 0, NOW_S + 2),
            ({"window": "24h"}, first, NOW_S + 1),
            ({"bucket_start": str(first), "bucket_end": str(NOW_S)}, first, NOW_S),
        ):
            expected = [
                oid for line in history for ts, oid in [line.split()] if start <= int(ts) < end
            ]
            ids = _walk_commit_pages(client, {"scope": scope, "limit": "1", **filters})
            assert ids == expected


def test_commit_walk_marks_uncertain_history_partial_and_resolves_tied_items(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "history"
    _import_history(repo, [("main", NOW_S, "")] * 8)
    monkeypatch.setattr(
        updates_routes,
        "core_update_sources",
        lambda: (CommitsUpdateSource(commits_cap=2, index_cap=5),),
    )
    paths_safe._set_root_dir(repo)
    client = TestClient(app)
    params = {"window": "all", "now": str(NOW_S)}
    rows: list[dict[str, Any]] = []
    for _ in range(3):
        body = client.get("/api/updates", params=params).json()
        assert body["sources"][0]["reason"] == "history_limit"
        assert body["sources"][0]["covers_since"] is None
        assert body["truncated"] and not body["complete"]
        rows.extend(body["rows"])
        params["after"] = body["next_after"]
    assert params["after"] is None
    assert len(rows) == len({r["id"] for r in rows}) == 5
    item = client.get("/api/updates/item", params={"type": "event", "id": rows[-1]["id"]})
    assert item.status_code == 200
    assert item.json()["item"] == rows[-1]


@pytest.mark.parametrize("scope", ["default", "all"])
def test_activity_keeps_whole_commits_when_git_output_exceeds_the_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scope: str
) -> None:
    repo = tmp_path / "history"
    repo.mkdir()
    _git(repo, "init", "-q", "--initial-branch=main")
    # Cut through the oldest subject after Git has emitted all the other fields.
    _commit(repo, "f", "0", "ø" * 40_000)
    actor = "Zoë\x1fLee"
    email = "zoe@example.org"
    titles: dict[str, str] = {}
    for n, day in enumerate((22, 22, 20)):
        title = f"Change {n}\x1fΩ"
        oid = _commit(
            repo,
            "f",
            str(n + 1),
            title,
            author_name=actor,
            author_email=email,
            when=f"2024-12-{day}T12:00:00Z",
        )
        titles[oid] = title
    revisions = _git(repo, "rev-list", "--timestamp", "HEAD").splitlines()
    expected = [line.split()[1] for line in sorted(revisions[:-1], reverse=True)]
    paths_safe._set_root_dir(repo)
    client = TestClient(app)
    monkeypatch.setattr(
        updates_routes, "core_update_sources", lambda: (CommitsUpdateSource(commits_cap=2),)
    )
    monkeypatch.setattr(
        git_process,
        "READ_POLICY",
        replace(git_process.READ_POLICY, max_bytes=git_process.read_chunk_bytes() + 1024),
    )
    params = {
        "sources": "commits",
        "window": "all",
        "scope": scope,
        "limit": "1",
        "now": str(NOW_S),
    }
    for oid in expected:
        response = client.get("/api/updates", params=params)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["sources"] == [
            {"id": "commits", "state": "ready", "reason": "history_limit", "covers_since": None}
        ]
        assert body["truncated"] and not body["complete"]
        (row,) = body["rows"]
        assert row["subject"]["id"] == oid
        assert row["title"] == titles[oid]
        assert row["actor"]["name"] == actor
        assert row["actor"]["contributor_id"] == contributor_id_for(actor, email)
        params["after"] = body["next_after"]
    assert params["after"] is None


def test_activity_byte_limit_requires_the_final_terminator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "history"
    _import_history(repo, [("main", NOW_S - n, "") for n in range(3)])
    paths_safe._set_root_dir(repo)
    client = TestClient(app)
    params = {"sources": "commits", "window": "all", "now": str(NOW_S)}
    size = len(
        _git(repo, "log", "-z", f"--format={updates_sources._UPDATES_LOG_FORMAT}", "HEAD").encode()
    )
    for budget, count in ((1, 0), (size - 1, 2), (size, 3)):
        GIT_ANSWERS.clear()
        monkeypatch.setattr(
            git_process,
            "READ_POLICY",
            replace(git_process.READ_POLICY, max_bytes=git_process.read_chunk_bytes() + budget),
        )
        body = client.get("/api/updates", params=params).json()
        assert body["sources"][0]["state"] == "ready"
        assert len(body["rows"]) == count
        assert body["complete"] == (count == 3)
        assert body["truncated"] == (count < 3)
        assert body["next_after"] is None


def test_activity_does_not_treat_an_oversized_record_as_a_clean_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "history"
    _import_history(repo, [("main", NOW_S, "")])
    paths_safe._set_root_dir(repo)
    client = TestClient(app)
    params = {"sources": "commits", "window": "all", "now": str(NOW_S)}
    with monkeypatch.context() as patch:
        patch.setattr(updates_sources, "_MAX_RECORD_BYTES", 10)
        failed = client.get("/api/updates", params=params).json()
    assert failed["sources"][0]["state"] == "failed"
    assert failed["truncated"] and not failed["complete"]
    recovered = client.get("/api/updates", params=params).json()
    assert recovered["complete"] and len(recovered["rows"]) == 1


def test_sparse_actor_reuses_the_walk_only_within_one_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    oids = _make_sample_repo(repo)
    paths_safe._set_root_dir(repo)
    client = TestClient(app)
    source = CommitsUpdateSource(commits_cap=1)
    monkeypatch.setattr(updates_routes, "core_update_sources", lambda: (source,))
    walks = 0
    run = updates_sources.run_git_at

    async def counted(args: list[str], *rest: Any, **kwargs: Any) -> bytes:
        nonlocal walks
        if "log" in args:
            walks += 1
        return await run(args, *rest, **kwargs)

    monkeypatch.setattr(updates_sources, "run_git_at", counted)
    params = {
        "sources": "commits",
        "window": "all",
        "actor": contributor_id_for("Alice", "alice@example.com"),
    }
    for n in range(2):
        GIT_ANSWERS.clear()
        body = client.get("/api/updates", params=params).json()
        assert [r["subject"]["id"] for r in body["rows"]] == [oids["c1"]]
        assert body["complete"] and body["next_after"] is None
        assert walks == n + 1


def test_recent_commits_without_a_selected_merge_source_walk_history_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "history"
    _import_history(repo, [("main", NOW_S - 90_000, ""), ("main", NOW_S - 10, "")])
    paths_safe._set_root_dir(repo)
    client = TestClient(app)

    class Merges:
        id = "pull-requests"
        kinds = frozenset({"merged"})

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            return UpdateSourceResult(coverage=SourceCoverage(id=self.id, state="ready"))

    register_update_source(Merges())
    walks: list[str] = []
    run = updates_sources.run_git_at

    async def counted(args: list[str], *rest: Any, **kwargs: Any) -> bytes:
        walks.extend(arg for arg in args if arg in ("log", "rev-list"))
        return await run(args, *rest, **kwargs)

    monkeypatch.setattr(updates_sources, "run_git_at", counted)
    for sources in ("commits", "commits,refs"):
        walks.clear()
        params = {"sources": sources, "window": "24h", "now": str(NOW_S)}
        body = client.get("/api/updates", params=params).json()
        assert [row["title"] for row in body["rows"]] == ["2"]
        assert body["complete"] and not body["truncated"]
        assert walks == ["log"]


@pytest.mark.parametrize("change", ["branch", "probe"])
def test_commit_cursor_rejects_changed_squash_pairing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    repo = tmp_path / "history"
    # The old root forces the fallback first-parent probe for this window.
    _import_history(repo, [("main", NOW_S - 90_000, "")])
    squash = _commit(repo, "f", "1", "Work (#12)", when=format_utc_timestamp(NOW_S - 20))
    _commit(repo, "f", "2", "Tip", when=format_utc_timestamp(NOW_S - 10))
    for branch in ("main", "master"):
        _git(repo, "update-ref", f"refs/remotes/origin/{branch}", "HEAD")
    _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    paths_safe._set_root_dir(repo)
    monkeypatch.setattr(
        updates_routes, "core_update_sources", lambda: (CommitsUpdateSource(commits_cap=1),)
    )

    class Pulls:
        id = "pull-requests"
        kinds = frozenset({"merged"})

        async def cache_token(self, query: UpdateSourceRequest) -> str:
            return "stable"

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            merged = UpdateChange(
                source_id=self.id,
                subject=Reference(type="pull-request", id="12"),
                at=NOW_S,
                kind="merged",
                title="Work",
                href="/pull/12",
                pull_number=12,
                pull_base_ref="main",
            )
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                changes=(merged,),
                token="stable",
            )

    register_update_source(Pulls())
    client = TestClient(app)
    params = {"sources": "commits,pull-requests", "window": "24h", "now": str(NOW_S)}
    run = updates_sources.run_git_at

    async def unavailable(args: list[str], *rest: Any, **kwargs: Any) -> bytes:
        if "--first-parent" in args:
            raise git_process.GitError("transient first-parent failure")
        return await run(args, *rest, **kwargs)

    def first_page(*, paired: bool) -> str:
        body = client.get("/api/updates", params=params).json()
        merged, tip = body["rows"]
        assert tip["title"] == "Tip"
        assert [row["subject"]["id"] for row in merged.get("associated", [])] == (
            [squash] if paired else []
        )
        assert body["next_after"]
        return body["next_after"]

    with monkeypatch.context() as patch:
        if change == "probe":
            patch.setattr(updates_sources, "run_git_at", unavailable)
        cursor = first_page(paired=change == "branch")
    if change == "branch":
        _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/master")
    # A transient failure must not leave a cached page with the wrong pairing.
    first_page(paired=change == "probe")
    stale = client.get("/api/updates", params={**params, "after": cursor})
    assert stale.status_code == 409
    assert stale.json()["code"] == "updates_stale"


def test_commit_cursor_rejects_reordered_merge_parents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "history"
    _import_history(
        repo,
        [
            ("main", NOW_S - 3, ""),
            ("side", NOW_S - 2, "from :1\n"),
            ("other", NOW_S - 1, "from :1\n"),
            ("main", NOW_S, "merge :2\nmerge :3\n"),
        ],
    )
    paths_safe._set_root_dir(repo)
    monkeypatch.setattr(
        updates_routes, "core_update_sources", lambda: (CommitsUpdateSource(commits_cap=1),)
    )
    client = TestClient(app)
    params = {"sources": "commits", "window": "all", "now": str(NOW_S)}
    cursor = client.get("/api/updates", params=params).json()["next_after"]
    assert cursor
    # The indexed OIDs and the first-parent chain stay put, but the second
    # parent now identifies a different potential merge.
    _git(repo, "replace", "--graft", "HEAD", "HEAD^1", "HEAD^3", "HEAD^2")
    stale = client.get("/api/updates", params={**params, "after": cursor})
    assert stale.status_code == 409
    assert stale.json()["code"] == "updates_stale"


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
        ("/api/updates", {"grouped": "maybe"}, "grouped"),
        ("/api/updates", {"now": "abc"}, "now"),
        ("/api/updates", {"now": "\u00b2"}, "now"),
        ("/api/updates", {"bucket_start": "\u00b2", "bucket_end": "1735689600"}, "bucket_start"),
        ("/api/updates", {"bucket_start": "1735689600", "bucket_end": "\u00b2"}, "bucket_end"),
        ("/api/updates", {"bucket_start": "2024-12-10T00:00:00Z"}, "bucket_end"),
        ("/api/updates", {"bucket_end": "2024-12-10T00:00:00Z"}, "bucket_start"),
        (
            "/api/updates",
            {"bucket_start": "2024-12-11T00:00:00Z", "bucket_end": "2024-12-10T00:00:00Z"},
            "bucket_start",
        ),
        ("/api/updates/item", {"type": "commit", "id": "x"}, "type"),
        ("/api/updates/item", {"type": "event", "id": ""}, "id"),
        (
            "/api/updates/item",
            {"type": "event", "id": "x", "bucket_start": "\u00b2", "bucket_end": "1735689600"},
            "bucket_start",
        ),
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
                supersedes_kinds=frozenset({("refs", "ref-moved")}),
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
    assert merged_row["associated_count"] == 1
    assert merged_row["associated"][0]["subject"]["id"] == oids["c2"]
    assert body["anchored_now"] == NOW_S
    assert body["grouped"] is True
    assert body["raw_counts_by_kind"]["commit"] == 2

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


# ── Review A regression coverage (A1, A2, A4, A5, A7, A8, A12, A13) ─────────


def test_etag_invalidates_when_update_row_closes_or_counts_by_kind_mutates(
    tmp_path: Path,
) -> None:
    """A1: Closing an open burst or mutating counts_by_kind must return 200 with a new ETag."""
    repo = tmp_path / "repo"
    _make_sample_repo(repo)
    paths_safe._set_root_dir(repo)
    burst_ts = 1_735_689_900  # 2025-01-01T00:05:00Z
    extra_events: list[UpdateChange] = []

    class _LiveBurstSource:
        @property
        def id(self) -> str:
            return "live-burst"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset({"push", "release"})

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            del query
            burst_oid = "a" * 40
            changes = [
                UpdateChange(
                    source_id=self.id,
                    subject=Reference(type="ref", id="refs/heads/feature"),
                    at=burst_ts,
                    kind="push",
                    count_key="pushes",
                    title="Pushed to feature",
                    href=f"/commit/{burst_oid}",
                    clumping=True,
                    gap_s=900,
                    member=Reference(type="commit", id=burst_oid),
                    tie_key=burst_oid,
                ),
                *extra_events,
            ]
            # Deliberately return a constant empty token to verify body-digest ETag honesty.
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                changes=tuple(changes),
                token="",
            )

    register_update_source(_LiveBurstSource())
    client = TestClient(app)

    open_now = burst_ts + 60  # 00:06:00Z (within 900s gap -> open: true)
    closed_now = burst_ts + 1200  # 00:25:00Z (past 900s gap -> open: false)

    open_res = client.get("/api/updates", params={"window": "30d", "now": str(open_now)})
    assert open_res.status_code == 200
    open_body = open_res.json()
    open_etag = open_res.headers["ETag"]
    open_update = next(r for r in open_body["rows"] if r["type"] == "update")
    assert open_update["open"] is True

    # Conditional request once the burst closes MUST return 200 with a fresh ETag (not 304)
    # while keeping generation stable so pagination does not falsely 409.
    closed_res = client.get(
        "/api/updates",
        params={"window": "30d", "now": str(closed_now)},
        headers={"If-None-Match": open_etag},
    )
    assert closed_res.status_code == 200
    assert closed_res.headers["ETag"] != open_etag
    closed_body = closed_res.json()
    assert closed_body["generation"] == open_body["generation"]
    closed_update = next(r for r in closed_body["rows"] if r["type"] == "update")
    assert closed_update["open"] is False

    # Same guarantee on /api/updates/item when UpdateRow.open flips.
    item_open = client.get(
        "/api/updates/item",
        params={"type": "update", "id": open_update["id"], "now": str(open_now)},
    )
    assert item_open.status_code == 200
    assert item_open.json()["item"]["open"] is True
    item_closed = client.get(
        "/api/updates/item",
        params={"type": "update", "id": open_update["id"], "now": str(closed_now)},
        headers={"If-None-Match": item_open.headers["ETag"]},
    )
    assert item_closed.status_code == 200
    assert item_closed.headers["ETag"] != item_open.headers["ETag"]
    assert item_closed.json()["item"]["open"] is False

    # When ?kinds=tag-created is active and counts_by_kind mutates under a blank token, ETag changes.
    tag_before = client.get(
        "/api/updates",
        params={"window": "30d", "kinds": "tag-created", "now": str(closed_now)},
    )
    assert tag_before.status_code == 200
    extra_events.append(
        UpdateChange(
            source_id="live-burst",
            subject=Reference(type="release", id="v2.0"),
            at=burst_ts + 30,
            kind="release",
            title="Release v2.0",
            href="/view/",
            tie_key="rel-2",
        )
    )
    tag_after = client.get(
        "/api/updates",
        params={"window": "30d", "kinds": "tag-created", "now": str(closed_now)},
        headers={"If-None-Match": tag_before.headers["ETag"]},
    )
    assert tag_after.status_code == 200
    assert tag_after.headers["ETag"] != tag_before.headers["ETag"]
    assert tag_after.json()["counts_by_kind"]["release"] == 1


def test_scope_default_on_feature_branch_excludes_feature_and_side_branch_first_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A2: scope=default walks only the default branch; on_default_branch uses first-parent."""
    repo = tmp_path / "repo"
    oids = _make_sample_repo(repo)
    # Create a side branch merged into main via --no-ff (2-parent merge) whose side commit
    # carries a ` (#98)` suffix, and a feature-branch commit carrying ` (#99)`.
    _git(repo, "checkout", "-q", "-b", "side-merged", "main")
    c_side = _commit(
        repo,
        "side_merged.txt",
        "from side\n",
        "side branch commit (#98)",
        when="2024-12-28T10:00:00Z",
    )
    _git(repo, "checkout", "-q", "main")
    _git(
        repo,
        "merge",
        "--no-ff",
        "-q",
        "-m",
        "Merge branch 'side-merged'",
        "side-merged",
        when="2024-12-28T10:05:00Z",
    )
    _git(repo, "checkout", "-q", "feature")
    c_feat_squash = _commit(
        repo,
        "feature_squash.txt",
        "off-default\n",
        "feature squash lookalike (#99)",
        when="2024-12-28T11:00:00Z",
    )
    paths_safe._set_root_dir(repo)

    class _PrProbeSource:
        @property
        def id(self) -> str:
            return "pr-probe"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset({"merged"})

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            del query
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                changes=(
                    UpdateChange(
                        source_id=self.id,
                        subject=Reference(type="pull-request", id="98"),
                        at=1_735_380_010,  # 2024-12-28T10:00:10Z (+10s after c_side)
                        kind="merged",
                        title="Pull 98",
                        href="/pull/98",
                        pull_number=98,
                        pull_base_ref="main",
                    ),
                    UpdateChange(
                        source_id=self.id,
                        subject=Reference(type="pull-request", id="99"),
                        at=1_735_383_610,  # 2024-12-28T11:00:10Z (+10s after c_feat_squash)
                        kind="merged",
                        title="Pull 99",
                        href="/pull/99",
                        pull_number=99,
                        pull_base_ref="main",
                    ),
                ),
                token="probe-1",
            )

    register_update_source(_PrProbeSource())

    # Spy on resolve_default_branch to prove it is NOT invoked twice per request.
    calls = 0
    real_resolve = updates_sources.resolve_default_branch

    async def _counted_resolve(*args: Any, **kwargs: Any) -> tuple[str | None, str | None]:
        nonlocal calls
        calls += 1
        return await real_resolve(*args, **kwargs)

    monkeypatch.setattr(updates_routes, "resolve_default_branch", _counted_resolve)
    monkeypatch.setattr(updates_sources, "resolve_default_branch", _counted_resolve)

    client = TestClient(app)

    # Checked out on `feature`: scope=default MUST exclude c_feat and c_feat_squash,
    # AND c_side (2nd-parent commit on main) MUST NOT pair via Tier 2b squash-merge!
    default_res = client.get(
        "/api/updates", params={"window": "all", "scope": "default", "now": str(NOW_S)}
    )
    assert default_res.status_code == 200
    assert calls == 1
    default_rows = default_res.json()["rows"]
    default_commit_ids = {
        r["subject"]["id"] for r in default_rows if r["type"] == "event" and r["kind"] == "commit"
    }
    assert oids["c_feat"] not in default_commit_ids
    assert c_feat_squash not in default_commit_ids
    assert c_side in default_commit_ids  # NOT collapsed into pull 98!
    pull98_default = next(r for r in default_rows if r["subject"]["id"] == "98")
    assert "merge_commit" not in pull98_default["detail"]

    # In scope=all, NEITHER c_feat_squash NOR c_side pairs via Tier 2b, and resolve runs once.
    calls = 0
    all_res = client.get(
        "/api/updates", params={"window": "all", "scope": "all", "now": str(NOW_S)}
    )
    assert all_res.status_code == 200
    assert calls == 1
    all_rows = all_res.json()["rows"]
    all_commit_ids = {
        r["subject"]["id"] for r in all_rows if r["type"] == "event" and r["kind"] == "commit"
    }
    assert c_feat_squash in all_commit_ids
    assert c_side in all_commit_ids
    pr98_all = next(r for r in all_rows if r["subject"]["id"] == "98")
    pr99_all = next(r for r in all_rows if r["subject"]["id"] == "99")
    assert "merge_commit" not in pr98_all["detail"]
    assert "merge_commit" not in pr99_all["detail"]


def test_updates_item_resolves_older_commit_past_commits_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A4: /api/updates/item narrows by item_id timestamp and resolves items past commits_cap."""
    repo = tmp_path / "repo"
    oids = _make_sample_repo(repo)
    paths_safe._set_root_dir(repo)
    monkeypatch.setattr(
        updates_routes,
        "core_update_sources",
        lambda: (CommitsUpdateSource(commits_cap=1), RefsUpdateSource()),
    )
    client = TestClient(app)

    # Full feed with cap=1 truncates and omits c1 (the oldest commit, 2024-11-15T10:00:00Z).
    feed = client.get(
        "/api/updates", params={"window": "all", "scope": "all", "now": str(NOW_S)}
    ).json()
    assert feed["truncated"] is True
    assert all(r["subject"]["id"] != oids["c1"] for r in feed["rows"])

    # Single-item lookup STILL resolves c1 via embedded timestamp narrowing!
    c1_id = f"commit/{oids['c1']}/commit@2024-11-15T10:00:00Z"
    item_res = client.get(
        "/api/updates/item",
        params={"type": "event", "id": c1_id, "now": str(NOW_S)},
    )
    assert item_res.status_code == 200
    assert item_res.json()["item"]["id"] == c1_id
    assert item_res.json()["item"]["title"] == "initial commit"


def test_route_paginates_long_utf8_ids_without_http_500(tmp_path: Path) -> None:
    """A5: End-to-end route pagination succeeds for rows with 500-char UTF-8 IDs."""
    folder = tmp_path / "plain"
    folder.mkdir()
    paths_safe._set_root_dir(folder)

    class _LongIdSource:
        @property
        def id(self) -> str:
            return "long-ids"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset({"ref-moved"})

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            del query
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                changes=(
                    UpdateChange(
                        source_id=self.id,
                        subject=Reference(type="ref", id=f"refs/heads/{'雪' * 450}"),
                        at=NOW_S - 60,
                        kind="ref-moved",
                        title="Long unicode branch",
                        href="/view/",
                        tie_key="1",
                    ),
                    UpdateChange(
                        source_id=self.id,
                        subject=Reference(type="ref", id="refs/heads/short"),
                        at=NOW_S - 120,
                        kind="ref-moved",
                        title="Short branch",
                        href="/view/",
                        tie_key="2",
                    ),
                ),
                token="long-v1",
            )

    register_update_source(_LongIdSource())
    client = TestClient(app)

    page1 = client.get("/api/updates", params={"limit": "1", "now": str(NOW_S)})
    assert page1.status_code == 200
    cursor = page1.json()["next_after"]
    assert cursor is not None
    page2 = client.get("/api/updates", params={"limit": "1", "after": cursor, "now": str(NOW_S)})
    assert page2.status_code == 200
    assert len(page2.json()["rows"]) == 1
    assert page2.json()["rows"][0]["title"] == "Short branch"


def test_core_supersedes_is_consumer_agnostic_and_fault_isolates_bad_plugins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A7: No hardcoded github-activity check; bad provider discovery and bad changes degrade."""
    repo = tmp_path / "repo"
    _make_sample_repo(repo)
    paths_safe._set_root_dir(repo)

    # 1. Source literally named "github-activity" WITHOUT supersedes_kinds must NOT suppress refs.
    class _NoSupersedeGithubActivity:
        @property
        def id(self) -> str:
            return "github-activity"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset({"push"})

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            del query
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                changes=(),
                token="empty",
            )

    # 2. Malformed plugin returning invalid kind / empty href / out-of-range timestamp degrades
    #    only itself to state="failed" without HTTP 500ing core commits/refs.
    class _MalformedChangeSource:
        @property
        def id(self) -> str:
            return "malformed-plugin"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset({"release"})

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            del query
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                changes=(
                    UpdateChange(
                        source_id=self.id,
                        subject=Reference(type="release", id="bad"),
                        at=NOW_S - 10,
                        kind="INVALID KIND",
                        title="Bad",
                        href="",
                    ),
                ),
                token="bad",
            )

    register_update_source(_NoSupersedeGithubActivity())
    register_update_source(_MalformedChangeSource())

    # 3. Failing cache.providers.update_sources_for must not HTTP 500 /api/updates.
    from metabrowser.cache import providers as cache_providers

    async def _boom_provider_discovery(_app: Any) -> tuple[UpdateSource, ...]:
        raise RuntimeError("provider discovery boom")

    monkeypatch.setattr(cache_providers, "update_sources_for", _boom_provider_discovery)

    client = TestClient(app)
    res = client.get("/api/updates", params={"window": "30d", "now": str(NOW_S)})
    assert res.status_code == 200
    body = res.json()
    # refs/ref-moved is STILL present because "github-activity" did not declare supersedes_kinds.
    assert body["counts_by_kind"]["ref-moved"] == 1
    assert body["counts_by_kind"]["commit"] == 2
    # Malformed source degraded cleanly to failed; core sources remained ready.
    by_src = {s["id"]: s for s in body["sources"]}
    assert by_src["commits"]["state"] == "ready"
    assert by_src["refs"]["state"] == "ready"
    assert by_src["malformed-plugin"]["state"] == "failed"
    assert by_src["malformed-plugin"]["reason"] == "source_failed"


def test_resolve_now_and_clock_stays_in_utc_hour_at_minute_59_and_keys_live_buckets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A8: :59:xx quantization stays inside the current UTC hour and live buckets carry minute."""
    # 2025-01-01T00:59:30Z -> quantized inclusive end-of-minute is 2025-01-01T00:59:59Z (same hour).
    t_59_30 = NOW_S + 3570
    monkeypatch.setattr(updates_routes.time, "time", lambda: float(t_59_30))

    now_s, clock_key = updates_routes._resolve_now_and_clock(
        window=UpdatesWindow.d30,
        explicit_now=None,
        has_bucket=False,
    )
    assert now_s == NOW_S + 3599  # 00:59:59Z, NOT 01:00:00Z!
    assert (now_s // 3600) * 3600 == NOW_S
    assert clock_key == f"min:{now_s // 60}"

    # Live bucket (overlapping current hour 00) includes minute in clock_key.
    _now_live, live_bucket_key = updates_routes._resolve_now_and_clock(
        window=UpdatesWindow.d30,
        explicit_now=None,
        has_bucket=True,
        bucket_end=NOW_S + 3600,
    )
    assert live_bucket_key == f"bucket:{now_s // 60}"

    # Purely historical bucket strictly before current hour 00 stays clock-invariant.
    _now_hist, hist_bucket_key = updates_routes._resolve_now_and_clock(
        window=UpdatesWindow.d30,
        explicit_now=None,
        has_bucket=True,
        bucket_end=NOW_S,
    )
    assert hist_bucket_key == "bucket"


def test_refs_update_source_preserves_non_origin_remote_prefix(tmp_path: Path) -> None:
    """A12: Fallback non-origin remote branches preserve refs/remotes/<remote>/ prefix."""
    work = tmp_path / "work"
    oids = _make_sample_repo(work)
    bare = tmp_path / "upstream_only.git"
    subprocess.run(["git", "clone", "--bare", "-q", str(work), str(bare)], check=True)
    # Replace refs/heads/* with only refs/remotes/upstream/* to exercise the fallback tier.
    _git(bare, "update-ref", "refs/remotes/upstream/main", oids["c3"])
    _git(bare, "update-ref", "refs/remotes/upstream/dev", oids["c_feat"])
    _git(bare, "update-ref", "-d", "refs/heads/main")
    _git(bare, "update-ref", "-d", "refs/heads/feature")

    target = repository_store_target(git_dir=bare)
    location = updates_routes.GitLocation.revision(target, oids["c3"])

    async def _read() -> UpdateSourceResult:
        ctx, _info = await git_repo.repo_info(location)
        assert ctx is not None
        query = UpdateSourceRequest(
            location=location,
            repo_context=ctx,
            window=UpdatesWindow.all,
            scope=UpdatesScope.all,
            since_s=None,
            until_s=None,
            now_s=NOW_S,
            default_branch="upstream/main",
        )
        return await RefsUpdateSource().read(query)

    result = asyncio.run(_read())
    ref_moved = [c for c in result.changes if c.kind == "ref-moved"]
    assert len(ref_moved) == 1
    assert ref_moved[0].subject == Reference(type="ref", id="refs/remotes/upstream/dev")
    assert ref_moved[0].detail["ref"] == "refs/remotes/upstream/dev"
    assert ref_moved[0].detail["branch"] == "upstream/dev"


def test_commits_and_refs_sources_enforce_caps_and_report_coverage(tmp_path: Path) -> None:
    """The source caps bound emitted changes and report the coverage horizon."""
    repo = tmp_path / "repo"
    _make_sample_repo(repo)
    location = updates_routes.GitLocation.filesystem(repo)

    async def _run() -> tuple[UpdateSourceResult, UpdateSourceResult]:
        ctx, _info = await git_repo.repo_info(location)
        assert ctx is not None
        default_branch, default_tip = await updates_sources.resolve_default_branch(
            location, served_ref="main"
        )
        query = UpdateSourceRequest(
            location=location,
            repo_context=ctx,
            window=UpdatesWindow.all,
            scope=UpdatesScope.all,
            since_s=None,
            until_s=None,
            now_s=NOW_S,
            default_branch=default_branch,
            served_ref="main",
            default_branch_tip=default_tip,
        )
        commits_res = await CommitsUpdateSource(commits_cap=2).read(query)
        refs_res = await RefsUpdateSource(refs_cap=1).read(query)
        return commits_res, refs_res

    commits_res, refs_res = asyncio.run(_run())

    assert commits_res.coverage.state == "ready"
    assert commits_res.truncated is True
    assert len(commits_res.changes) == 2
    assert commits_res.coverage.covers_since == format_utc_timestamp(
        min(c.at for c in commits_res.changes)
    )

    assert refs_res.coverage.state == "ready"
    assert refs_res.truncated is True
    assert len(refs_res.changes) == 1
    assert refs_res.coverage.covers_since == format_utc_timestamp(refs_res.changes[0].at)


def test_cacheable_update_source_enables_route_memo_and_uncacheable_source_skips_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    _make_sample_repo(repo)
    paths_safe._set_root_dir(repo)

    token_box = ["v1"]
    compose_calls = 0
    real_compose = updates_routes.compose_updates

    async def counted_compose(*args: Any, **kwargs: Any) -> Any:
        nonlocal compose_calls
        compose_calls += 1
        return await real_compose(*args, **kwargs)

    monkeypatch.setattr(updates_routes, "compose_updates", counted_compose)

    class _CacheableSource:
        @property
        def id(self) -> str:
            return "cacheable-plugin"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset({"release"})

        async def cache_token(self, query: UpdateSourceRequest) -> str | None:
            del query
            return token_box[0]

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            del query
            ver = token_box[0]
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                changes=(
                    UpdateChange(
                        source_id=self.id,
                        subject=Reference(type="release", id=ver),
                        at=NOW_S - 60,
                        kind="release",
                        title=f"Release {ver}",
                        href="/view/",
                        tie_key=ver,
                    ),
                ),
                token=ver,
            )

    register_update_source(_CacheableSource())
    client = TestClient(app)

    r1 = client.get("/api/updates", params={"window": "30d", "now": str(NOW_S)})
    assert r1.status_code == 200
    assert compose_calls == 1
    etag1 = r1.headers["ETag"]
    assert any(row["title"] == "Release v1" for row in r1.json()["rows"])

    # Repeat 200 and conditional 304 hit route_memo with 0 additional compose_updates calls.
    r2 = client.get("/api/updates", params={"window": "30d", "now": str(NOW_S)})
    assert r2.status_code == 200
    assert r2.headers["ETag"] == etag1
    assert compose_calls == 1

    r304 = client.get(
        "/api/updates",
        params={"window": "30d", "now": str(NOW_S)},
        headers={"If-None-Match": etag1},
    )
    assert r304.status_code == 304
    assert compose_calls == 1

    # Changing cache_token immediately invalidates route_memo and returns the new release.
    token_box[0] = "v2"
    r3 = client.get(
        "/api/updates",
        params={"window": "30d", "now": str(NOW_S)},
        headers={"If-None-Match": etag1},
    )
    assert r3.status_code == 200
    assert r3.headers["ETag"] != etag1
    assert compose_calls == 2
    assert any(row["title"] == "Release v2" for row in r3.json()["rows"])

    # Adding an uncacheable custom source (no cache_token method) safely skips route_memo.
    class _UncacheableSource:
        @property
        def id(self) -> str:
            return "uncacheable-plugin"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset({"release"})

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            del query
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"), token="live"
            )

    register_update_source(_UncacheableSource())
    assert (
        client.get("/api/updates", params={"window": "30d", "now": str(NOW_S)}).status_code == 200
    )
    assert (
        client.get("/api/updates", params={"window": "30d", "now": str(NOW_S)}).status_code == 200
    )
    assert compose_calls == 4


def test_activity_continuations_reuse_only_stable_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    _make_sample_repo(repo)
    paths_safe._set_root_dir(repo)
    monkeypatch.setattr(updates_routes.time, "time", lambda: float(NOW_S))
    reads = 0
    revision = "1"

    class Releases:
        id = "releases"
        kinds = frozenset({"release"})

        async def cache_token(self, query: UpdateSourceRequest) -> str:
            return revision

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            nonlocal reads
            reads += 1
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"),
                token=revision,
                changes=tuple(
                    UpdateChange(
                        source_id=self.id,
                        subject=Reference(type="release", id=str(n)),
                        at=NOW_S - n,
                        kind="release",
                        title=str(n),
                        href="/view/",
                    )
                    for n in range(8)
                ),
            )

    register_update_source(Releases())
    client = TestClient(app)
    query = {"limit": "2", "sources": "releases"}
    page = client.get("/api/updates", params=query).json()
    query["now"] = str(page["anchored_now"])
    while page["next_after"]:
        query["after"] = page["next_after"]
        cached = client.get("/api/updates", params=query)
        assert cached.status_code == 200
        page = cached.json()
    assert reads == 1
    assert [r["title"] for r in page["rows"]] == ["6", "7"]
    GIT_ANSWERS.clear()
    assert client.get("/api/updates", params=query).json() == page
    assert reads == 2
    revision = "2"
    assert client.get("/api/updates", params=query).status_code == 409


def test_requested_sources_skips_excluded_extra_source_cache_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A9: Explicit ?sources= skips cache_token() probes for excluded extra sources."""
    repo = tmp_path / "repo"
    _make_sample_repo(repo)
    paths_safe._set_root_dir(repo)

    token_calls = 0
    compose_calls = 0
    real_compose = updates_routes.compose_updates

    async def counted_compose(*args: Any, **kwargs: Any) -> Any:
        nonlocal compose_calls
        compose_calls += 1
        return await real_compose(*args, **kwargs)

    monkeypatch.setattr(updates_routes, "compose_updates", counted_compose)

    class _TrackedSource:
        @property
        def id(self) -> str:
            return "tracked-extra"

        @property
        def kinds(self) -> frozenset[str]:
            return frozenset({"release"})

        async def cache_token(self, query: UpdateSourceRequest) -> str | None:
            nonlocal token_calls
            assert query.default_branch is None
            assert query.default_branch_tip is None
            token_calls += 1
            return "v1"

        async def read(self, query: UpdateSourceRequest) -> UpdateSourceResult:
            del query
            return UpdateSourceResult(
                coverage=SourceCoverage(id=self.id, state="ready"), token="v1"
            )

    register_update_source(_TrackedSource())
    client = TestClient(app)

    # Git-only query (?sources=commits) never probes excluded extra sources and still memoizes.
    r1 = client.get(
        "/api/updates", params={"window": "30d", "sources": "commits", "now": str(NOW_S)}
    )
    assert r1.status_code == 200
    r2 = client.get(
        "/api/updates", params={"window": "30d", "sources": "commits", "now": str(NOW_S)}
    )
    assert r2.status_code == 200
    assert token_calls == 0
    assert compose_calls == 1

    # Query including tracked-extra (or all sources) DOES probe its cache_token (pre + post compose)
    # and then serves the repeat request from route_memo with 1 token probe and 0 recomposes.
    r3 = client.get("/api/updates", params={"window": "30d", "now": str(NOW_S)})
    assert r3.status_code == 200
    assert token_calls == 2
    assert compose_calls == 2
    r4 = client.get("/api/updates", params={"window": "30d", "now": str(NOW_S)})
    assert r4.status_code == 200
    assert token_calls == 3
    assert compose_calls == 2
