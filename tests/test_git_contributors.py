"""Unit, property, and route tests for ``/api/git/contributors``, ``/api/git/contributor``, and packed ``PulseIndex``."""

from __future__ import annotations

import array
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tracemalloc
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

from metabrowser import home as home_module
from metabrowser import paths_safe
from metabrowser.git import process as git_process
from metabrowser.git import pulse as pulse_module
from metabrowser.git import ref_state as ref_state_module
from metabrowser.git import repo as git_repo
from metabrowser.git import shallow as git_shallow
from metabrowser.git import wire as git_wire
from metabrowser.git.history import clear_kept_scopes
from metabrowser.git.process import (
    GitLocation,
    GitOutputTooLargeError,
    GitTimeoutError,
    repository_store_target,
)
from metabrowser.git.pulse import (
    MAX_CONTRIBUTOR_DETAIL_IDS,
    MAX_CONTRIBUTOR_QUERY_LEN,
    PULSE_INDEX_SCHEMA_VERSION,
    ContributorAxis,
    ContributorSort,
    ContributorWindow,
    GitContributorDetailResponse,
    GitContributorRow,
    GitContributorsResponse,
    GitContributorsTotals,
    GitPulseResponse,
    PulseCadenceUnit,
    PulseIndex,
    PulseIndexService,
    PulseProgress,
    PulseProgressState,
    PulseScope,
    PulseWindow,
    clear_pulse_cache,
    contributor_id_for,
)
from metabrowser.git.ref_state import clear_ref_state_cache
from metabrowser.git.route_memo import GIT_ANSWERS
from metabrowser.git.tree_source import git_revision_subject
from metabrowser.home import METABROWSER_CACHE_DIR_ENV
from metabrowser.server import app
from metabrowser.source import attach_subject, reset_source_session
from metabrowser.source_routes import PIN_HEADER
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


def _git(
    cwd: Path,
    *args: str,
    author_name: str = "Alice",
    author_email: str = "alice@example.com",
    when: str = "2024-12-15T12:00:00Z",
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
    files: dict[str, str],
    message: str,
    *,
    author_name: str = "Alice",
    author_email: str = "alice@example.com",
    when: str = "2024-12-15T12:00:00Z",
    committer_when: str | None = None,
    allow_empty: bool = False,
) -> str:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        _git(root, "add", rel)
    extra = ["--allow-empty"] if allow_empty else []
    _git(
        root,
        "commit",
        "-q",
        *extra,
        "-m",
        message,
        author_name=author_name,
        author_email=author_email,
        when=when,
        committer_when=committer_when,
    )
    return _git(root, "rev-parse", "HEAD")


def _init_repo(root: Path, *, object_format: str = "sha1") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    extra = [f"--object-format={object_format}"] if object_format != "sha1" else []
    _git(root, "init", "-q", *extra, "-b", "main")
    return root


def _forget_everything() -> None:
    GIT_ANSWERS.clear()
    clear_kept_scopes()
    clear_ref_state_cache()
    git_repo.clear_repo_cache()
    clear_pulse_cache()


@contextmanager
def _serving(root: Path) -> Generator[TestClient]:
    previous = paths_safe.ROOT_DIR
    reset_source_session()
    paths_safe._set_root_dir(root)
    _forget_everything()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        reset_source_session()
        paths_safe._set_root_dir(previous)
        _forget_everything()


# ── Packed first_parent_oids / first_parent_timestamps Parity ────────────────


@pytest.mark.parametrize("object_format", ["sha1", "sha256"])
def test_packed_first_parent_columns_sha1_and_sha256_round_trip_and_splice(
    tmp_path: Path, object_format: str
) -> None:
    repo = _init_repo(tmp_path / f"repo-{object_format}", object_format=object_format)
    c1 = _commit(repo, {"a.txt": "1\n"}, "c1", when="2024-11-10T10:00:00Z")
    c2 = _commit(repo, {"b.txt": "2\n"}, "c2", when="2024-12-05T10:00:00Z")
    expected_stride = 32 if object_format == "sha256" else 20

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context1, _ = await git_repo.repo_info(location)
        assert context1 is not None
        state1 = await ref_state_module.ref_state(location)
        service = PulseIndexService()

        r1 = await service.get_pulse(
            location=location,
            context=context1,
            scope=PulseScope.default,
            window=PulseWindow.d30,
            include_churn=True,
            sync=True,
            now=1735689600,
            state=state1,
            served_ref="main",
        )
        assert r1.churn.files == 1
        idx1 = service._ready[(location.identity, PulseScope.default)]
        assert idx1.schema_version == PULSE_INDEX_SCHEMA_VERSION
        assert idx1.object_format == object_format
        assert len(idx1.first_parent_timestamps) == 2
        assert len(idx1.first_parent_oids) == 2 * expected_stride
        assert idx1.first_parent_oids[:expected_stride].hex() == c2
        assert idx1.first_parent_oids[expected_stride:].hex() == c1

        # JSON round-trip preserves packed columns and rejects corrupt schema or length.
        payload = idx1.to_json_dict()
        restored = PulseIndex.from_json_dict(json.loads(json.dumps(payload)))
        assert restored == idx1

        bad_version = dict(payload, schema_version=1)
        with pytest.raises(ValueError, match="schema_version"):
            PulseIndex.from_json_dict(bad_version)
        bad_len = dict(payload, first_parent_oids="aa" * 5)
        with pytest.raises(ValueError, match="first_parent_oids"):
            PulseIndex.from_json_dict(bad_len)

        # Fast-forward with a new commit and verify spliced packed spine matches cold walk.
        c3 = _commit(repo, {"c.txt": "3\n4\n"}, "c3", when="2024-12-20T10:00:00Z")
        git_repo.clear_repo_cache()
        context2, _ = await git_repo.repo_info(location)
        assert context2 is not None
        state2 = await ref_state_module.ref_state(location)

        r_inc = await service.get_pulse(
            location=location,
            context=context2,
            scope=PulseScope.default,
            window=PulseWindow.d30,
            include_churn=True,
            sync=True,
            now=1735689600,
            state=state2,
            served_ref="main",
        )
        idx_inc = service._ready[(location.identity, PulseScope.default)]
        assert len(idx_inc.first_parent_timestamps) == 3
        assert len(idx_inc.first_parent_oids) == 3 * expected_stride
        assert idx_inc.first_parent_oids[:expected_stride].hex() == c3

        cold_service = PulseIndexService()
        r_cold = await cold_service.get_pulse(
            location=location,
            context=context2,
            scope=PulseScope.default,
            window=PulseWindow.d30,
            include_churn=True,
            sync=True,
            now=1735689600,
            state=state2,
            served_ref="main",
        )
        idx_cold = cold_service._ready[(location.identity, PulseScope.default)]
        assert idx_inc.first_parent_oids == idx_cold.first_parent_oids
        assert idx_inc.first_parent_timestamps == idx_cold.first_parent_timestamps
        assert r_inc == r_cold
        await service.close_all()
        await cold_service.close_all()

    asyncio.run(scenario())


# ── Co-authored-by: Parsing, Pulse Backward Parity, & Fast-Forward Merge ─────


def test_coauthor_trailer_parsing_edge_cases_pulse_parity_and_fast_forward(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path / "repo")
    # Commit 1: primary Alice with multiple co-authors, folded multi-line trailer,
    # case-insensitive key, duplicate co-author, self-coauthor, name-only trailer,
    # and unrelated Signed-off-by trailer.
    msg1 = (
        "feat: core change\n\n"
        "Body paragraph mentioning Co-authored-by: Fake <fake@example.com> ignored.\n\n"
        "Signed-off-by: Signer <signer@example.com>\n"
        "Co-authored-by: Alice <alice@example.com>\n"
        "Co-Authored-By: Carol\n"
        "  Smith <carol@example.com>\n"
        "co-authored-by: Carol Smith <CAROL@example.com>\n"
        "Co-authored-by: Dave NoEmail\n"
    )
    c1 = _commit(
        repo,
        {"src/a.py": "1\n"},
        msg1,
        author_name="Alice",
        author_email="alice@example.com",
        when="2024-12-05T10:00:00Z",
    )
    # Commit 2: primary Bob co-authored by Alice and Carol.
    msg2 = (
        "feat: second change\n\n"
        "Co-authored-by: Alice <alice@example.com>\n"
        "Co-authored-by: Carol Smith <carol@example.com>\n"
    )
    _commit(
        repo,
        {"src/b.py": "2\n"},
        msg2,
        author_name="Bob",
        author_email="bob@example.com",
        when="2024-12-10T10:00:00Z",
    )

    alice_id = contributor_id_for("Alice", "alice@example.com")
    bob_id = contributor_id_for("Bob", "bob@example.com")
    carol_id = contributor_id_for("Carol Smith", "carol@example.com")
    dave_id = contributor_id_for("Dave NoEmail", "")

    with _serving(repo) as client:
        # 1. /api/git/pulse MUST stay strictly primary-author-only (zero regression!).
        pulse_resp = client.get("/api/git/pulse?sync=1&now=1735689600")
        assert pulse_resp.status_code == 200
        pulse = GitPulseResponse.model_validate(pulse_resp.json())
        assert pulse.totals.contributors_total == 2
        assert pulse.totals.contributors_window == 2
        assert {c.id for c in pulse.top_contributors} == {alice_id, bob_id}
        alice_pulse = next(c for c in pulse.top_contributors if c.id == alice_id)
        # Alice's primary sample_commit_oid must stay her primary commit c1, NOT Bob's commit!
        assert alice_pulse.sample_commit_oid == c1
        assert alice_pulse.commits == 1

        # 2. /api/git/contributors with default include_coauthors=0 hides co-author-only records.
        r_no_co = client.get("/api/git/contributors?sync=1&now=1735689600")
        assert r_no_co.status_code == 200
        no_co = GitContributorsResponse.model_validate(r_no_co.json())
        assert no_co.totals.contributors_total == 2
        assert no_co.totals.contributors_matching == 2
        assert {r.id for r in no_co.rows} == {alice_id, bob_id}
        assert all(r.coauthored_commits == 0 for r in no_co.rows)

        # 3. include_coauthors=1 surfaces Carol (folded + deduplicated = 2) and Dave (name-only = 1),
        # excludes Fake (body paragraph), Signer (Signed-off-by), and Alice's self-coauthor.
        r_co = client.get("/api/git/contributors?include_coauthors=1&sync=1&now=1735689600")
        assert r_co.status_code == 200
        co = GitContributorsResponse.model_validate(r_co.json())
        assert co.totals.contributors_total == 4
        assert co.totals.contributors_matching == 4
        by_id = {r.id: r for r in co.rows}
        assert set(by_id) == {alice_id, bob_id, carol_id, dave_id}
        # Alice: 1 primary + 1 co-authored (self-coauthor on c1 excluded).
        assert by_id[alice_id].commits == 1
        assert by_id[alice_id].coauthored_commits == 1
        assert by_id[alice_id].share == 0.5
        assert by_id[alice_id].sample_commit_oid == c1
        assert sum(by_id[alice_id].sparkline) == 2
        # Carol: co-author-only (0 primary, 2 co-authored, folded name normalized).
        assert by_id[carol_id].title == "Carol Smith"
        assert by_id[carol_id].commits == 0
        assert by_id[carol_id].coauthored_commits == 2
        assert by_id[carol_id].share == 0.0
        assert sum(by_id[carol_id].sparkline) == 2
        # Dave: name-only co-author.
        assert by_id[dave_id].title == "Dave NoEmail"
        assert by_id[dave_id].commits == 0
        assert by_id[dave_id].coauthored_commits == 1
        assert sum(by_id[dave_id].sparkline) == 1

        # 4. Fast-forward promoting prior co-author-only Carol to a primary author AND adding
        # a new co-author Eve must match a cold walk bit-for-bit!
        c3 = _commit(
            repo,
            {"src/c.py": "3\n"},
            "feat: carol first primary\n\nCo-authored-by: Eve <eve@example.com>\n",
            author_name="Carol Primary",
            author_email="carol@example.com",
            when="2024-12-20T10:00:00Z",
        )
        r_inc = client.get("/api/git/contributors?include_coauthors=1&sync=1&now=1735689600")
        assert r_inc.status_code == 200
        inc_body = r_inc.json()
        inc_parsed = GitContributorsResponse.model_validate(inc_body)
        inc_by_id = {r.id: r for r in inc_parsed.rows}
        # Carol's primary commit c3 must take precedence for sample_commit_oid and display name!
        assert inc_by_id[carol_id].commits == 1
        assert inc_by_id[carol_id].coauthored_commits == 2
        assert inc_by_id[carol_id].sample_commit_oid == c3
        assert inc_by_id[carol_id].title == "Carol Primary"

        _forget_everything()
        r_cold = client.get("/api/git/contributors?include_coauthors=1&sync=1&now=1735689600")
        assert r_cold.status_code == 200
        assert inc_body == r_cold.json()


# ── /api/git/contributors: Windows, Scopes, Sorts, Search, Bots, Paging, Parity ─


def test_contributors_windows_sorts_search_bots_and_pulse_axis_parity(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    # Spread commits across 1y / 90d / 30d / older-than-1y boundaries relative to 2025-01-01.
    _commit(
        repo,
        {"a.txt": "1\n"},
        "ancient",
        author_name="Zara",
        author_email="zara-secret@corp.invalid",
        when="2022-06-01T10:00:00Z",
    )
    _commit(
        repo,
        {"b.txt": "2\n"},
        "last year",
        author_name="Alice",
        author_email="alice-private@example.com",
        when="2024-06-01T10:00:00Z",
    )
    _commit(
        repo,
        {"c.txt": "3\n"},
        "within 90d",
        author_name="Bob",
        author_email="bob@example.com",
        when="2024-11-01T10:00:00Z",
    )
    _commit(
        repo,
        {"d.txt": "4\n"},
        "within 30d #1",
        author_name="Alice",
        author_email="alice-private@example.com",
        when="2024-12-15T10:00:00Z",
    )
    _commit(
        repo,
        {"e.txt": "5\n"},
        "within 30d #2",
        author_name="dependabot[bot]",
        author_email="49699333+dependabot[bot]@users.noreply.github.com",
        when="2024-12-25T10:00:00Z",
    )
    _git(repo, "checkout", "-q", "-b", "side")
    _commit(
        repo,
        {"side.txt": "s\n"},
        "side branch commit",
        author_name="SideAuthor",
        author_email="side@example.com",
        when="2024-12-28T10:00:00Z",
    )
    _git(repo, "checkout", "-q", "main")

    now = int(datetime(2025, 1, 1, 0, 0, 0, tzinfo=UTC).timestamp())
    alice_id = contributor_id_for("Alice", "alice-private@example.com")
    zara_id = contributor_id_for("Zara", "zara-secret@corp.invalid")
    bot_id = contributor_id_for(
        "dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com"
    )
    side_id = contributor_id_for("SideAuthor", "side@example.com")

    with _serving(repo) as client:
        # 1. Shared axis & timeline parity with /api/git/pulse across all 4 windows & both scopes.
        for scope in ("default", "all"):
            for window in ("all", "1y", "90d", "30d"):
                p_resp = client.get(
                    f"/api/git/pulse?scope={scope}&window={window}&sync=1&now={now}"
                )
                c_resp = client.get(
                    f"/api/git/contributors?scope={scope}&window={window}&sync=1&now={now}"
                )
                assert p_resp.status_code == 200
                assert c_resp.status_code == 200
                # Zero raw emails anywhere in /api/git/contributors.
                assert "alice-private@example.com" not in c_resp.text
                assert "zara-secret@corp.invalid" not in c_resp.text
                assert "bob@example.com" not in c_resp.text
                assert "side@example.com" not in c_resp.text

                pulse = GitPulseResponse.model_validate(p_resp.json())
                contrib = GitContributorsResponse.model_validate(c_resp.json())
                assert contrib.axis.unit == pulse.cadence.unit
                assert contrib.axis.bucket_step == pulse.cadence.bucket_step
                assert contrib.axis.bucket_count == len(pulse.cadence.buckets)
                assert contrib.timeline == pulse.cadence.buckets
                assert contrib.totals.commits_window == pulse.totals.commits_window
                assert contrib.totals.contributors_total == pulse.totals.contributors_total
                assert contrib.totals.contributors_matching == pulse.totals.contributors_window
                assert (
                    0
                    <= (contrib.totals.contributors_matching or 0)
                    <= (contrib.totals.contributors_total or 0)
                )
                assert (
                    0
                    <= (contrib.totals.contributors_active_30d or 0)
                    <= (contrib.totals.contributors_total or 0)
                )
                if window == "30d":
                    assert (
                        contrib.totals.contributors_matching
                        == contrib.totals.contributors_active_30d
                    )
                if window == "all":
                    assert contrib.totals.contributors_matching == contrib.totals.contributors_total
                for row in contrib.rows:
                    assert len(row.sparkline) == contrib.axis.bucket_count
                    assert sum(row.sparkline) == row.commits

        # 2. Scope isolation: side branch author appears ONLY in scope=all.
        r_def = GitContributorsResponse.model_validate(
            client.get(f"/api/git/contributors?scope=default&sync=1&now={now}").json()
        )
        r_all = GitContributorsResponse.model_validate(
            client.get(f"/api/git/contributors?scope=all&sync=1&now={now}").json()
        )
        assert side_id not in {r.id for r in r_def.rows}
        assert side_id in {r.id for r in r_all.rows}

        # 3. Sorts: commits, recent, name.
        by_commits = GitContributorsResponse.model_validate(
            client.get(f"/api/git/contributors?sort=commits&sync=1&now={now}").json()
        )
        assert by_commits.rows[0].id == alice_id  # 2 commits
        by_recent = GitContributorsResponse.model_validate(
            client.get(f"/api/git/contributors?sort=recent&sync=1&now={now}").json()
        )
        assert by_recent.rows[0].id == bot_id  # 2024-12-25
        by_name = GitContributorsResponse.model_validate(
            client.get(f"/api/git/contributors?sort=name&sync=1&now={now}").json()
        )
        assert [r.title for r in by_name.rows] == ["Alice", "Bob", "dependabot[bot]", "Zara"]

        # 4. include_bots=0 drops dependabot from rows, totals, and active_30d.
        no_bots = GitContributorsResponse.model_validate(
            client.get(f"/api/git/contributors?include_bots=0&sync=1&now={now}").json()
        )
        assert bot_id not in {r.id for r in no_bots.rows}
        assert no_bots.totals.contributors_total == 3
        assert no_bots.totals.contributors_active_30d == 1  # only Alice in 30d

        # 5. Search q matches name, normalized email key, and contributor_id without leaking email.
        q_email = client.get(f"/api/git/contributors?q=CORP.INVALID&sync=1&now={now}")
        assert q_email.status_code == 200
        assert "zara-secret@corp.invalid" not in q_email.text
        q_email_body = GitContributorsResponse.model_validate(q_email.json())
        assert [r.id for r in q_email_body.rows] == [zara_id]
        assert q_email_body.totals.contributors_matching == 1
        assert q_email_body.totals.contributors_total == 4

        q_id = GitContributorsResponse.model_validate(
            client.get(f"/api/git/contributors?q={alice_id}&sync=1&now={now}").json()
        )
        assert [r.id for r in q_id.rows] == [alice_id]


def test_contributors_cursor_pagination_every_page_cut_and_stale_generation(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path / "repo")
    for idx in range(7):
        _commit(
            repo,
            {f"f{idx}.txt": f"{idx}\n"},
            f"c{idx}",
            author_name=f"User {idx}",
            author_email=f"user{idx}@example.com",
            when=f"2024-12-{10 + idx:02d}T10:00:00Z",
        )

    with _serving(repo) as client:
        full = GitContributorsResponse.model_validate(
            client.get("/api/git/contributors?sort=name&limit=50&sync=1&now=1735689600").json()
        )
        assert len(full.rows) == 7
        assert full.next_after is None

        # Exhaustively verify every page size 1..8 concatenates cleanly to `full.rows`.
        for page_size in range(1, 9):
            collected: list[GitContributorRow] = []
            cursor: str | None = None
            seen_cursors: set[str] = set()
            while True:
                qs = f"/api/git/contributors?sort=name&limit={page_size}&sync=1&now=1735689600"
                if cursor is not None:
                    qs += f"&after={cursor}"
                resp = client.get(qs)
                assert resp.status_code == 200
                page = GitContributorsResponse.model_validate(resp.json())
                collected.extend(page.rows)
                if page.next_after is None:
                    break
                assert page.next_after not in seen_cursors
                seen_cursors.add(page.next_after)
                cursor = page.next_after
            assert collected == list(full.rows), f"page_size={page_size}"

        # Capture a live cursor, advance HEAD, and confirm HTTP 409 contributors_stale!
        first_page = GitContributorsResponse.model_validate(
            client.get("/api/git/contributors?limit=2&sync=1&now=1735689600").json()
        )
        assert first_page.next_after is not None
        stale_cursor = first_page.next_after

        _commit(
            repo,
            {"new.txt": "x\n"},
            "new commit",
            author_name="User 99",
            author_email="user99@example.com",
            when="2024-12-28T10:00:00Z",
        )
        r_stale = client.get(
            f"/api/git/contributors?limit=2&after={stale_cursor}&sync=1&now=1735689600"
        )
        assert r_stale.status_code == 409
        assert r_stale.json()["code"] == "contributors_stale"


def test_contributors_non_repo_unborn_orphan_and_param_validation(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "note.txt").write_text("hi\n")
    with _serving(plain) as client:
        r_list = client.get("/api/git/contributors?sync=1")
        assert r_list.status_code == 200
        assert r_list.json() == {"is_repo": False, "reason": "not_a_repo"}
        r_det = client.get("/api/git/contributor?id=git:000000000000&sync=1")
        assert r_det.status_code == 200
        assert r_det.json() == {"is_repo": False, "reason": "not_a_repo"}

    unborn = _init_repo(tmp_path / "unborn")
    with _serving(unborn) as client:
        r_u = client.get("/api/git/contributors?sync=1&now=1735689600")
        assert r_u.status_code == 200
        u = GitContributorsResponse.model_validate(r_u.json())
        assert u.complete is True
        assert u.rows == ()
        assert u.axis.bucket_count == 0
        # Stale cursor against unborn returns 409.
        r_u_stale = client.get("/api/git/contributors?after=v1:0000000000000000:1&sync=1")
        assert r_u_stale.status_code == 409
        assert r_u_stale.json()["code"] == "contributors_stale"
        # Contributor detail on unborn returns 404.
        r_u_det = client.get("/api/git/contributor?id=git:000000000000&sync=1")
        assert r_u_det.status_code == 404
        assert r_u_det.json()["code"] == "contributor_not_found"

    # Orphan branch with existing main branch: scope=default empty, scope=all populated.
    orphan = _init_repo(tmp_path / "orphan")
    _commit(orphan, {"a.txt": "1\n"}, "c1", when="2024-12-10T10:00:00Z")
    _git(orphan, "checkout", "-q", "--orphan", "fresh-orphan")
    with _serving(orphan) as client:
        r_odef = GitContributorsResponse.model_validate(
            client.get("/api/git/contributors?scope=default&sync=1&now=1735689600").json()
        )
        assert r_odef.totals.contributors_total == 0
        assert r_odef.totals.commits_all == 1
        r_oall = GitContributorsResponse.model_validate(
            client.get("/api/git/contributors?scope=all&sync=1&now=1735689600").json()
        )
        assert r_oall.totals.contributors_total == 1
        assert len(r_oall.rows) == 1

    # Invalid params -> 400 invalid_param; out-of-range numeric limit clamped cleanly.
    repo = _init_repo(tmp_path / "params")
    _commit(repo, {"a.txt": "1\n"}, "c1", when="2024-12-10T10:00:00Z")
    with _serving(repo) as client:
        bad_list = [
            ("window=24h", "window"),
            ("scope=every", "scope"),
            ("sort=prs", "sort"),
            ("include_bots=yes", "include_bots"),
            ("include_coauthors=2", "include_coauthors"),
            ("sync=nope", "sync"),
            ("now=abc", "now"),
            ("after=bad", "after"),
            ("after=v1:0123456789abcdef:0", "after"),
            ("after=v1:short:1", "after"),
            (f"q={'a' * (MAX_CONTRIBUTOR_QUERY_LEN + 1)}", "q"),
        ]
        for qs, param in bad_list:
            resp = client.get(f"/api/git/contributors?{qs}")
            assert resp.status_code == 400, qs
            assert resp.json()["code"] == "invalid_param"
            assert resp.json()["param"] == param

        # Numeric limit clamping (non-numeric / 0 / huge all succeed).
        for raw_limit in ("abc", "0", "-5", "99999"):
            resp = client.get(f"/api/git/contributors?limit={raw_limit}&sync=1&now=1735689600")
            assert resp.status_code == 200
            GitContributorsResponse.model_validate(resp.json())

        # Invalid params on /api/git/contributor -> 400 invalid_param.
        too_many_ids = ",".join(f"git:{i:012x}" for i in range(MAX_CONTRIBUTOR_DETAIL_IDS + 1))
        bad_detail = [
            ("", "id"),
            ("id=", "id"),
            ("id=gh:octocat", "id"),
            ("id=git:1234", "id"),
            ("id=git:zzzzzzzzzzzz", "id"),
            ("id=git:000000000000,", "id"),
            (f"id={too_many_ids}", "id"),
            ("id=git:000000000000&scope=bad", "scope"),
            ("id=git:000000000000&include_identities=maybe", "include_identities"),
            ("id=git:000000000000&sync=2", "sync"),
        ]
        for qs, param in bad_detail:
            resp = client.get(f"/api/git/contributor?{qs}")
            assert resp.status_code == 400, qs
            assert resp.json()["code"] == "invalid_param"
            assert resp.json()["param"] == param


# ── /api/git/contributor: Multi-ID, Areas, Privacy, Shallow, 404 Zero-Spawn ──


def test_contributor_detail_multi_id_areas_privacy_and_substring_postfilter(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path / "repo")
    # Substring email trap: al@example.com vs mal@example.com; name-only "Al" vs "Alice".
    _commit(
        repo,
        {"secret/leak.txt": "nope\n"},
        "mal commit",
        author_name="Mal",
        author_email="mal@example.com",
        when="2024-12-01T10:00:00Z",
    )
    _commit(
        repo,
        {"README.md": "hi\n", "src/a.py": "1\n", "src/b.py": "2\n"},
        "al commit 1",
        author_name="Al Work",
        author_email="al@example.com",
        when="2024-12-05T10:00:00Z",
    )
    _commit(
        repo,
        {"src/c.py": "3\n", "tests/t1.py": "t\n"},
        "al personal commit\n\nCo-authored-by: Al Work <al@example.com>\n",
        author_name="Al Personal",
        author_email="al.personal@example.com",
        when="2024-12-10T10:00:00Z",
    )
    # Create a real merge commit authored by Al Work — MUST be excluded from `areas`!
    _git(repo, "checkout", "-q", "-b", "topic")
    _commit(
        repo,
        {"vendor/big.txt": "v\n"},
        "topic commit by mal",
        author_name="Mal",
        author_email="mal@example.com",
        when="2024-12-12T10:00:00Z",
    )
    _git(repo, "checkout", "-q", "main")
    _commit(
        repo,
        {"docs/guide.md": "d\n"},
        "al commit 2",
        author_name="Al Work",
        author_email="al@example.com",
        when="2024-12-14T10:00:00Z",
    )
    _git(
        repo,
        "merge",
        "-q",
        "--no-ff",
        "-m",
        "merge topic",
        "topic",
        author_name="Al Work",
        author_email="al@example.com",
        when="2024-12-15T10:00:00Z",
    )
    # Empty commit by Al Work.
    _commit(
        repo,
        {},
        "empty commit",
        author_name="Al Work",
        author_email="al@example.com",
        when="2024-12-16T10:00:00Z",
        allow_empty=True,
    )
    # Side-branch commit by Al Personal to test cross-scope commits_default vs commits_all.
    _git(repo, "checkout", "-q", "-b", "extra")
    _commit(
        repo,
        {"scripts/run.sh": "echo hi\n"},
        "extra branch commit",
        author_name="Al Personal",
        author_email="al.personal@example.com",
        when="2024-12-18T10:00:00Z",
    )
    _git(repo, "checkout", "-q", "main")

    id_work = contributor_id_for("Al Work", "al@example.com")
    id_personal = contributor_id_for("Al Personal", "al.personal@example.com")

    with _serving(repo) as client:
        # 1. Default detail keeps identities=[] and leaks ZERO raw emails!
        r_priv = client.get(f"/api/git/contributor?id={id_work}&sync=1")
        assert r_priv.status_code == 200
        assert "al@example.com" not in r_priv.text
        assert "mal@example.com" not in r_priv.text
        priv = GitContributorDetailResponse.model_validate(r_priv.json())
        assert priv.contributor is not None
        assert priv.contributor.identities == ()
        assert priv.contributor.commits == 4  # c1, c2, merge, empty
        assert priv.contributor.coauthored_commits == 1
        assert priv.contributor.commits_default == 4
        # scope=all not indexed yet on multi-branch repo -> honest None, never fabricated 0!
        assert priv.contributor.commits_all is None
        # Mal's commits MUST NOT appear in recent_commits or areas.
        assert all("mal" not in c.title for c in priv.recent_commits)
        # Non-merge commits by Al Work: c1 ({(root), src}), c2 ({docs}), empty ({}) => 3 scanned.
        assert priv.areas_commits_scanned == 3
        assert priv.areas_truncated is False
        assert priv.areas_unavailable_reason is None
        area_map = {a.path: (a.commits, a.share) for a in priv.areas}
        assert "secret" not in area_map
        assert "vendor" not in area_map
        # src touched 2 files in 1 commit -> counts as 1 commit, not 2!
        assert area_map == {
            "(root)": (1, round(1 / 3, 4)),
            "docs": (1, round(1 / 3, 4)),
            "src": (1, round(1 / 3, 4)),
        }

        # 2. Multi-ID merged query (comma-separated AND repeated id=) is order-independent,
        # deduplicates cross-identity co-authorship, and discloses emails ONLY with include_identities=1.
        r_m1 = client.get(
            f"/api/git/contributor?id={id_work},{id_personal}&include_identities=1&sync=1"
        )
        r_m2 = client.get(
            f"/api/git/contributor?id={id_personal}&id={id_work}&include_identities=1&sync=1"
        )
        assert r_m1.status_code == 200 and r_m2.status_code == 200
        assert r_m1.json() == r_m2.json()
        assert r_m1.headers["etag"] == r_m2.headers["etag"]
        merged = GitContributorDetailResponse.model_validate(r_m1.json())
        assert merged.contributor is not None
        assert merged.contributor.commits == 5
        # Al Personal's commit had Co-authored-by: Al Work -> deduplicated to 0 when merged!
        assert merged.contributor.coauthored_commits == 0
        assert merged.contributor.emails_count == 2
        assert {i.email for i in merged.contributor.identities} == {
            "al@example.com",
            "al.personal@example.com",
        }
        assert merged.areas_commits_scanned == 4
        merged_areas = {a.path: a.commits for a in merged.areas}
        assert merged_areas["src"] == 2  # touched in both Al Work c1 and Al Personal commit!

        # 3. Once scope=all is indexed, default detail reports exact commits_all and rotates ETag.
        etag_before = r_priv.headers["etag"]
        r_all = client.get(f"/api/git/contributor?id={id_work},{id_personal}&scope=all&sync=1")
        assert r_all.status_code == 200
        all_det = GitContributorDetailResponse.model_validate(r_all.json())
        assert all_det.contributor is not None
        assert all_det.contributor.commits_default == 5
        assert all_det.contributor.commits_all == 6

        r_priv_after = client.get(f"/api/git/contributor?id={id_work}&sync=1")
        assert r_priv_after.status_code == 200
        assert r_priv_after.headers["etag"] != etag_before
        priv_after = GitContributorDetailResponse.model_validate(r_priv_after.json())
        assert priv_after.contributor is not None
        assert priv_after.contributor.commits_all == 4

        # 4. Unknown contributor ID returns HTTP 404 with ZERO Git subprocess spawns!
        with (
            mock.patch.object(
                git_process, "run_git_at", side_effect=AssertionError("unexpected run_git_at")
            ),
            mock.patch.object(
                git_process, "spawn_git_at", side_effect=AssertionError("unexpected spawn_git_at")
            ),
        ):
            r_404 = client.get("/api/git/contributor?id=git:deadbeefcafe&sync=1")
            assert r_404.status_code == 404
            assert r_404.json() == {"error": "unknown contributor", "code": "contributor_not_found"}


def test_contributor_detail_coauthor_only_zero_git_spawns_and_email_less_disclosure(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(
        repo,
        {"a.txt": "1\n"},
        "init\n\nCo-authored-by: GhostNameOnly\n",
        author_name="Alice",
        author_email="alice@example.com",
        when="2024-12-10T10:00:00Z",
    )
    ghost_id = contributor_id_for("GhostNameOnly", "")

    with _serving(repo) as client:
        # Warm the index first via contributors.
        r_list = client.get("/api/git/contributors?include_coauthors=1&sync=1&now=1735689600")
        assert r_list.status_code == 200

        # Detail for a co-author-only record MUST spawn zero git log commands!
        with (
            mock.patch.object(
                git_process, "run_git_at", side_effect=AssertionError("unexpected run_git_at")
            ),
            mock.patch.object(
                git_process, "spawn_git_at", side_effect=AssertionError("unexpected spawn_git_at")
            ),
        ):
            r_det = client.get(f"/api/git/contributor?id={ghost_id}&include_identities=1&sync=1")
            assert r_det.status_code == 200
            det = GitContributorDetailResponse.model_validate(r_det.json())
            assert det.contributor is not None
            assert det.contributor.commits == 0
            assert det.contributor.coauthored_commits == 1
            assert det.contributor.identities[0].name == "GhostNameOnly"
            assert det.contributor.identities[0].email is None
            assert det.recent_commits == ()
            assert det.areas == ()


def test_contributor_areas_truncation_and_shallow_boundary_honesty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Part 1: areas_truncated=True when matching non-merge commits exceed areas_max_commits.
    repo = _init_repo(tmp_path / "trunc-repo")
    for idx in range(5):
        _commit(
            repo,
            {f"dir{idx % 2}/f{idx}.txt": f"{idx}\n"},
            f"c{idx}",
            when=f"2024-12-{10 + idx:02d}T10:00:00Z",
        )
    alice_id = contributor_id_for("Alice", "alice@example.com")

    async def check_truncation() -> None:
        location = GitLocation.filesystem(repo)
        context, _ = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)
        service = PulseIndexService(areas_max_commits=3)
        res = await service.get_contributor_detail(
            location=location,
            context=context,
            contributor_ids=(alice_id,),
            scope=PulseScope.default,
            commits_limit=2,
            sync=True,
            state=state,
            served_ref="main",
        )
        assert res is not None
        det, _ = res
        assert len(det.recent_commits) == 2
        assert det.areas_commits_scanned == 3
        assert det.areas_truncated is True
        assert det.areas_unavailable_reason is None
        await service.close_all()

    asyncio.run(check_truncation())

    # Part 2: Shallow clone excludes grafted boundary commit from areas; depth=1 reports history_unavailable.
    origin = _init_repo(tmp_path / "origin")
    _commit(origin, {"old/a.txt": "1\n"}, "c1", when="2024-11-01T10:00:00Z")
    _commit(origin, {"grafted/b.txt": "2\n"}, "c2", when="2024-12-01T10:00:00Z")
    _commit(origin, {"real/c.txt": "3\n"}, "c3", when="2024-12-20T10:00:00Z")

    shallow2 = tmp_path / "shallow2"
    _git(tmp_path, "clone", "-q", "--depth=2", f"file://{origin}", str(shallow2))
    with _serving(shallow2) as client:
        r2 = client.get(f"/api/git/contributor?id={alice_id}&sync=1")
        assert r2.status_code == 200
        d2 = GitContributorDetailResponse.model_validate(r2.json())
        assert d2.shallow is True
        # Boundary commit c2 (which would list old/ + grafted/) is skipped; only c3 (real/) counts!
        assert d2.areas_commits_scanned == 1
        assert [a.path for a in d2.areas] == ["real"]

    shallow1 = tmp_path / "shallow1"
    _git(tmp_path, "clone", "-q", "--depth=1", f"file://{origin}", str(shallow1))
    with _serving(shallow1) as client:
        r1 = client.get(f"/api/git/contributor?id={alice_id}&sync=1")
        assert r1.status_code == 200
        d1 = GitContributorDetailResponse.model_validate(r1.json())
        assert d1.shallow is True
        assert d1.areas == ()
        assert d1.areas_commits_scanned == 0
        assert d1.areas_unavailable_reason == "history_unavailable"

    # Part 3: Fail-closed unreadable shallow boundary skips areas log completely.
    with monkeypatch.context() as mp:
        mp.setattr(git_shallow, "read_boundary", lambda _p: None)
        with _serving(origin) as client:
            r_unreadable = client.get(f"/api/git/contributor?id={alice_id}&sync=1")
            assert r_unreadable.status_code == 200
            du = GitContributorDetailResponse.model_validate(r_unreadable.json())
            assert du.shallow is True
            assert du.areas == ()
            assert du.areas_commits_scanned == 0
            assert du.areas_unavailable_reason == "history_unavailable"


# ── Single-Flight Sync=0, Memoization/304, Pinned Store, Cache Isolation ─────


def test_sync0_shared_single_flight_between_pulse_and_contributors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, {"a.txt": "1\n"}, "c1", when="2024-12-10T10:00:00Z")
    alice_id = contributor_id_for("Alice", "alice@example.com")

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context, _ = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)

        started = asyncio.Event()
        release = asyncio.Event()
        walks = 0
        real_stream = pulse_module._stream_log_walk

        async def gated_walk(*args: Any, **kwargs: Any) -> Any:
            nonlocal walks
            walks += 1
            started.set()
            await release.wait()
            return await real_stream(*args, **kwargs)

        monkeypatch.setattr(pulse_module, "_stream_log_walk", gated_walk)
        service = PulseIndexService()

        # sync=0 on contributors starts the single-flight walk and returns honest provisional state.
        c0 = await service.get_contributors(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=ContributorWindow.all,
            sort=ContributorSort.commits,
            q="",
            include_bots=True,
            include_coauthors=False,
            after=None,
            limit=50,
            sync=False,
            now=1735689600,
            state=state,
            served_ref="main",
        )
        assert c0.progress.state is PulseProgressState.indexing
        assert c0.complete is False
        assert c0.rows == ()
        assert c0.totals == GitContributorsTotals()
        await asyncio.wait_for(started.wait(), timeout=5.0)

        # sync=0 on contributor detail joins the SAME walk and stays honestly provisional.
        d0_res = await service.get_contributor_detail(
            location=location,
            context=context,
            contributor_ids=(alice_id,),
            scope=PulseScope.default,
            sync=False,
            state=state,
            served_ref="main",
        )
        assert d0_res is not None
        d0, _ = d0_res
        assert d0.progress.state is PulseProgressState.indexing
        assert d0.contributor is None
        assert d0.recent_commits == ()

        # sync=1 on pulse shares the exact same walk (1 walk total across all 3 endpoints!).
        p_task = asyncio.create_task(
            service.get_pulse(
                location=location,
                context=context,
                scope=PulseScope.default,
                window=PulseWindow.all,
                include_churn=False,
                sync=True,
                now=1735689600,
                state=state,
                served_ref="main",
            )
        )
        release.set()
        p_ready = await asyncio.wait_for(p_task, timeout=5.0)
        assert p_ready.progress.state is PulseProgressState.ready
        assert walks == 1

        c_ready = await service.get_contributors(
            location=location,
            context=context,
            scope=PulseScope.default,
            window=ContributorWindow.all,
            sort=ContributorSort.commits,
            q="",
            include_bots=True,
            include_coauthors=False,
            after=None,
            limit=50,
            sync=True,
            now=1735689600,
            state=state,
            served_ref="main",
        )
        assert c_ready.progress.state is PulseProgressState.ready
        assert c_ready.complete is True
        assert len(c_ready.rows) == 1
        assert walks == 1
        await service.close_all()

    asyncio.run(scenario())


def test_contributors_and_detail_etag_304_invalidation_and_transient_areas_no_memo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, {"src/a.py": "1\n"}, "c1", when="2024-12-10T10:00:00Z")
    alice_id = contributor_id_for("Alice", "alice@example.com")

    with _serving(repo) as client:
        # 1. /api/git/contributors ETag + 304 with zero Git spawns and single ref walk.
        r1 = client.get("/api/git/contributors?sync=1&now=1735689600")
        assert r1.status_code == 200
        etag1 = r1.headers["etag"]
        # Distinct explicit now on window=all gets distinct ETag (contributors_active_30d depends on now!).
        r1_later = client.get("/api/git/contributors?sync=1&now=1740000000")
        assert r1_later.headers["etag"] != etag1
        assert r1.json()["totals"]["contributors_active_30d"] == 1
        assert r1_later.json()["totals"]["contributors_active_30d"] == 0

        walk_count = 0
        real_read_state = ref_state_module._read_state

        def counting_read_state(*args: Any, **kwargs: Any) -> str | None:
            nonlocal walk_count
            walk_count += 1
            return real_read_state(*args, **kwargs)

        with (
            mock.patch.object(
                git_process, "run_git_at", side_effect=AssertionError("unexpected run_git_at")
            ),
            mock.patch.object(
                git_process, "spawn_git_at", side_effect=AssertionError("unexpected spawn_git_at")
            ),
            monkeypatch.context() as mp,
        ):
            mp.setattr(ref_state_module, "_read_state", counting_read_state)
            r2 = client.get(
                "/api/git/contributors?sync=1&now=1735689600", headers={"If-None-Match": etag1}
            )
            assert r2.status_code == 304
            assert walk_count == 1

        # 2. /api/git/contributor ETag + 304 with zero Git spawns.
        d1 = client.get(f"/api/git/contributor?id={alice_id}&sync=1")
        assert d1.status_code == 200
        detag = d1.headers["etag"]
        with (
            mock.patch.object(
                git_process, "run_git_at", side_effect=AssertionError("unexpected run_git_at")
            ),
            mock.patch.object(
                git_process, "spawn_git_at", side_effect=AssertionError("unexpected spawn_git_at")
            ),
        ):
            d2 = client.get(
                f"/api/git/contributor?id={alice_id}&sync=1", headers={"If-None-Match": detag}
            )
            assert d2.status_code == 304

        # 3. Transient areas timeout (`too_costly`) is NOT memoized and recovers on next request.
        GIT_ANSWERS.clear()
        real_spawn_git_at = pulse_module.spawn_git_at
        area_calls = 0

        async def flaky_areas(args: Any, location: Any, **kwargs: Any) -> Any:
            nonlocal area_calls
            if "--name-only" in args:
                area_calls += 1
                if area_calls == 1:
                    raise GitTimeoutError("areas timed out")
            return await real_spawn_git_at(args, location, **kwargs)

        with monkeypatch.context() as mp:
            mp.setattr(pulse_module, "spawn_git_at", flaky_areas)
            d_to = client.get(f"/api/git/contributor?id={alice_id}&sync=1")
            assert d_to.status_code == 200
            assert d_to.json()["areas_unavailable_reason"] == "too_costly"
            assert "etag" not in {k.lower() for k in d_to.headers}
            assert len(GIT_ANSWERS) == 0

            d_ok = client.get(f"/api/git/contributor?id={alice_id}&sync=1")
            assert d_ok.status_code == 200
            assert d_ok.json()["areas_unavailable_reason"] is None
            assert "etag" in {k.lower() for k in d_ok.headers}
            assert area_calls == 2


def test_pinned_store_no_path_leak_pin_changed_and_local_zero_cache_touch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Part 1: Bare mirror RepositoryStoreTarget + SourcePinGuard 409 pin_changed.
    origin = tmp_path / "origin"
    origin.mkdir(parents=True, exist_ok=True)
    _git(origin, "init", "-q", "-b", "trunk")
    _commit(origin, {"src/a.py": "1\n"}, "c1", when="2024-12-05T10:00:00Z")
    head_oid = _commit(origin, {"docs/b.md": "2\n"}, "c2", when="2024-12-20T10:00:00Z")
    alice_id = contributor_id_for("Alice", "alice@example.com")

    mirror = tmp_path / "secret-store-dir" / "mirror.git"
    mirror.parent.mkdir(parents=True)
    _git(tmp_path, "init", "--bare", "-q", str(mirror))
    _git(mirror, "fetch", "-q", str(origin), "+refs/heads/*:refs/remotes/origin/*")
    target = repository_store_target(git_dir=mirror)

    async def pin() -> Any:
        pinned = await git_revision_subject(
            target=target,
            commit_oid=head_oid,
            store_identity="test-mirror",
            ref="refs/remotes/origin/trunk",
        )
        await pinned.aclose()
        return pinned

    subject = asyncio.run(pin())
    previous = paths_safe.ROOT_DIR
    reset_source_session()
    _forget_everything()
    try:
        attach_subject(subject)
        with TestClient(app) as client:
            r_list = client.get("/api/git/contributors?sync=1&now=1735689600")
            assert r_list.status_code == 200
            assert "secret-store-dir" not in r_list.text
            assert str(tmp_path) not in r_list.text
            GitContributorsResponse.model_validate(r_list.json())

            r_det = client.get(f"/api/git/contributor?id={alice_id}&sync=1")
            assert r_det.status_code == 200
            assert "secret-store-dir" not in r_det.text
            det = GitContributorDetailResponse.model_validate(r_det.json())
            assert det.areas_commits_scanned == 2

            # SourcePinGuard refuses a stale X-Metabrowser-Pin on both routes!
            stale_pin = "0" * 40
            for path in (
                "/api/git/contributors?sync=1&now=1735689600",
                f"/api/git/contributor?id={alice_id}&sync=1",
            ):
                refused = client.get(path, headers={PIN_HEADER: stale_pin})
                assert refused.status_code == 409
                assert refused.json()["code"] == "pin_changed"
    finally:
        reset_source_session()
        paths_safe._set_root_dir(previous)
        _forget_everything()

    # Part 2: Local folder browsing NEVER touches the application cache!
    cache_dir = tmp_path / "untouched-cache"
    monkeypatch.setenv(METABROWSER_CACHE_DIR_ENV, str(cache_dir))
    for name in ("application_cache", "ensure_home", "validate_private_home"):
        monkeypatch.setattr(
            home_module,
            name,
            mock.Mock(side_effect=AssertionError(f"contributors called metabrowser.home.{name}")),
        )
    with _serving(origin) as client:
        assert client.get("/api/git/contributors?sync=1&now=1735689600").status_code == 200
        assert client.get(f"/api/git/contributor?id={alice_id}&sync=1").status_code == 200
    assert not cache_dir.exists()


# ── Wire Model Invariants & Lazy Re-exports ──────────────────────────────────


def test_contributor_wire_models_and_lazy_reexports() -> None:
    # Lazy re-exports through metabrowser.git.wire expose all 10 new models.
    for name in (
        "ContributorArea",
        "ContributorAxis",
        "ContributorSort",
        "ContributorWindow",
        "GitAuthorIdentityDisclosure",
        "GitContributorDetail",
        "GitContributorDetailResponse",
        "GitContributorRow",
        "GitContributorsResponse",
        "GitContributorsTotals",
    ):
        assert getattr(git_wire, name) is getattr(pulse_module, name)

    # Rejects fabricated zeros while indexing.
    with pytest.raises(ValidationError):
        GitContributorsResponse(
            rows=(),
            next_after=None,
            complete=False,
            truncated=False,
            generation="abc",
            scope=PulseScope.default,
            window=ContributorWindow.all,
            progress=PulseProgress(state=PulseProgressState.indexing, commits_scanned=0),
            totals=GitContributorsTotals(contributors_total=0),
            axis=ContributorAxis(unit=PulseCadenceUnit.week, bucket_count=0),
            timeline=(),
        )

    # Rejects timeline / sparkline mismatch against axis.bucket_count.
    with pytest.raises(ValidationError):
        GitContributorsResponse(
            rows=(),
            next_after=None,
            complete=True,
            truncated=False,
            generation="abc",
            scope=PulseScope.default,
            window=ContributorWindow.all,
            progress=PulseProgress(state=PulseProgressState.ready, commits_scanned=0),
            totals=GitContributorsTotals(
                contributors_total=0,
                contributors_matching=0,
                contributors_active_30d=0,
                commits_window=0,
            ),
            axis=ContributorAxis(
                start="2024-12-01T00:00:00Z",
                end="2024-12-08T00:00:00Z",
                unit=PulseCadenceUnit.week,
                bucket_count=1,
            ),
            timeline=(),
        )

    # Rejects extra fields on closed models.
    with pytest.raises(ValidationError):
        GitContributorsTotals.model_validate({"contributors_total": 1, "email": "nope@example.com"})

    # Rejects ready detail response with contributor=None.
    with pytest.raises(ValidationError):
        GitContributorDetailResponse(
            generation="abc",
            scope=PulseScope.default,
            progress=PulseProgress(state=PulseProgressState.ready, commits_scanned=1),
            contributor=None,
        )

    # Verify contributor_id_for matches SHA-256 prefix contract.
    expected = f"git:{hashlib.sha256(b'alice@example.com').hexdigest()[:12]}"
    assert contributor_id_for("Alice", "ALICE@EXAMPLE.COM") == expected


# ── Review A Regression Tests (A1–A7) ────────────────────────────────────────


def test_contributor_detail_non_ascii_uppercase_on_pinned_store_c_locale(
    tmp_path: Path,
) -> None:
    """A1: Non-ASCII uppercase emails/names work identically under STORE_READ_POLICY (LC_ALL=C)."""
    origin = _init_repo(tmp_path / "origin")
    _commit(
        origin,
        {"ascii/a.py": "1\n"},
        "ascii commit",
        author_name="Alice",
        author_email="alice@example.com",
        when="2024-12-01T10:00:00Z",
    )
    _commit(
        origin,
        {"ui/app.py": "1\n"},
        "elodie commit",
        author_name="Élodie",
        author_email="",
        when="2024-12-05T10:00:00Z",
    )
    _commit(
        origin,
        {"core/lib.py": "2\n"},
        "umlaut commit",
        author_name="User",
        author_email="Üser@Example.com",
        when="2024-12-10T10:00:00Z",
    )
    # Kelvin sign U+212A lowercases to ASCII 'k' in Python while raw UTF-8 bytes are non-ASCII.
    head_oid = _commit(
        origin,
        {"math/temp.py": "3\n"},
        "kelvin commit",
        author_name="Kelvin",
        author_email="\u212aelvin@Example.com",
        when="2024-12-15T10:00:00Z",
    )

    mirror = tmp_path / "mirror.git"
    _git(tmp_path, "init", "--bare", "-q", str(mirror))
    _git(mirror, "fetch", "-q", str(origin), "+refs/heads/*:refs/remotes/origin/*")
    target = repository_store_target(git_dir=mirror)

    alice_id = contributor_id_for("Alice", "alice@example.com")
    elodie_id = contributor_id_for("Élodie", "")
    umlaut_id = contributor_id_for("User", "Üser@Example.com")
    kelvin_id = contributor_id_for("Kelvin", "\u212aelvin@Example.com")

    async def scenario() -> None:
        location = GitLocation.revision(target, head_oid)
        context, _ = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)
        service = PulseIndexService()
        try:
            for cid, expected_dir, expected_title, expected_email in (
                (elodie_id, "ui", "elodie commit", None),
                (umlaut_id, "core", "umlaut commit", "üser@example.com"),
                (kelvin_id, "math", "kelvin commit", "kelvin@example.com"),
            ):
                res = await service.get_contributor_detail(
                    location=location,
                    context=context,
                    contributor_ids=(cid,),
                    scope=PulseScope.default,
                    include_identities=True,
                    sync=True,
                    state=state,
                    served_ref="main",
                )
                assert res is not None
                det, _ = res
                assert det.contributor is not None
                assert det.contributor.commits == 1
                assert [c.title for c in det.recent_commits] == [expected_title]
                assert det.areas_commits_scanned == 1
                assert det.areas_truncated is False
                assert det.areas_unavailable_reason is None
                assert [a.path for a in det.areas] == [expected_dir]
                assert det.contributor.identities[0].email == expected_email

            # Multi-ID merge combining an ASCII email author and a non-ASCII email-less author.
            merged_res = await service.get_contributor_detail(
                location=location,
                context=context,
                contributor_ids=(alice_id, elodie_id),
                scope=PulseScope.default,
                sync=True,
                state=state,
                served_ref="main",
            )
            assert merged_res is not None
            merged, _ = merged_res
            assert merged.contributor is not None
            assert merged.contributor.commits == 2
            assert {c.title for c in merged.recent_commits} == {"ascii commit", "elodie commit"}
            assert merged.areas_commits_scanned == 2
            assert {a.path for a in merged.areas} == {"ascii", "ui"}
        finally:
            await service.close_all()

    asyncio.run(scenario())


def test_contributor_detail_no_prefilter_starvation_shallow_boundary_or_mixed_email(
    tmp_path: Path,
) -> None:
    """A2: No -n starvation for Al/<>/unknown, accurate shallow areas_truncated, and mixed keys."""
    # Part 1: Fast-import 210 newer Alice commits and 15 newer Bob <> commits ahead of Al <> and "" <>.
    repo = _init_repo(tmp_path / "starvation")
    stream_lines: list[str] = []
    base_ts = 1_700_000_000

    def add_fast_commit(
        mark: int, parent: int | None, name: str, email: str, path: str, msg: str
    ) -> None:
        ts = base_ts + mark * 60
        stream_lines.append("commit refs/heads/main")
        stream_lines.append(f"mark :{mark}")
        stream_lines.append(f"author {name} <{email}> {ts} +0000")
        stream_lines.append(f"committer {name} <{email}> {ts} +0000")
        stream_lines.append(f"data {len(msg)}\n{msg}")
        if parent is not None:
            stream_lines.append(f"from :{parent}")
        body = f"v{mark}\n"
        stream_lines.append(f"M 100644 inline {path}")
        stream_lines.append(f"data {len(body)}\n{body}")

    add_fast_commit(1, None, "Al", "", "al_dir/f.txt", "al only commit")
    add_fast_commit(2, 1, "", "", "anon_dir/f.txt", "anon only commit")
    prev = 2
    for i in range(15):
        prev += 1
        add_fast_commit(prev, prev - 1, "Bob", "", f"bob_dir/b{i}.txt", f"bob {i}")
    for i in range(210):
        prev += 1
        add_fast_commit(
            prev, prev - 1, "Alice", "alice@example.com", f"alice_dir/a{i}.txt", f"alice {i}"
        )

    proc = subprocess.run(
        ["git", "-C", str(repo), "fast-import", "--quiet"],
        input=("\n".join(stream_lines) + "\n").encode("utf-8"),
        check=True,
        capture_output=True,
    )
    assert proc.returncode == 0
    _git(repo, "checkout", "-q", "-f", "main")

    al_id = contributor_id_for("Al", "")
    anon_id = contributor_id_for("", "")

    with _serving(repo) as client:
        for cid, expected_title, expected_dir in (
            (al_id, "al only commit", "al_dir"),
            (anon_id, "anon only commit", "anon_dir"),
        ):
            resp = client.get(f"/api/git/contributor?id={cid}&sync=1")
            assert resp.status_code == 200
            det = GitContributorDetailResponse.model_validate(resp.json())
            assert det.contributor is not None
            assert det.contributor.commits == 1
            assert [c.title for c in det.recent_commits] == [expected_title]
            assert det.areas_commits_scanned == 1
            assert det.areas_truncated is False
            assert det.areas_unavailable_reason is None
            assert [a.path for a in det.areas] == [expected_dir]

    # Part 2: Shallow boundary commit newer than 3 non-shallow main commits must not consume
    # areas_max_commits budget or misreport areas_truncated=False.
    origin = _init_repo(tmp_path / "shallow-origin")
    _commit(origin, {"base/m0.txt": "0\n"}, "m0", when="2024-11-01T10:00:00Z")
    _commit(origin, {"main_dir/m1.txt": "1\n"}, "m1", when="2024-11-02T10:00:00Z")
    _commit(origin, {"main_dir/m2.txt": "2\n"}, "m2", when="2024-11-03T10:00:00Z")
    _commit(origin, {"main_dir/m3.txt": "3\n"}, "m3", when="2024-11-04T10:00:00Z")
    _git(origin, "checkout", "-q", "--orphan", "feat")
    _git(origin, "rm", "-rf", "-q", ".")
    _commit(origin, {"feat_old/f0.txt": "0\n"}, "f0", when="2024-12-10T10:00:00Z")
    _commit(origin, {"feat_dir/f1.txt": "1\n"}, "f1", when="2024-12-20T10:00:00Z")
    _git(origin, "checkout", "-q", "main")

    shallow = tmp_path / "shallow-multi"
    _git(tmp_path, "clone", "-q", "--depth=4", "--branch", "main", f"file://{origin}", str(shallow))
    _git(shallow, "fetch", "-q", "--depth=1", "origin", "feat:refs/heads/feat")
    alice_id = contributor_id_for("Alice", "alice@example.com")

    async def check_shallow_truncation() -> None:
        location = GitLocation.filesystem(shallow)
        context, _ = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)

        svc_trunc = PulseIndexService(areas_max_commits=2)
        try:
            r_trunc = await svc_trunc.get_contributor_detail(
                location=location,
                context=context,
                contributor_ids=(alice_id,),
                scope=PulseScope.all,
                sync=True,
                state=state,
                served_ref="main",
            )
            assert r_trunc is not None
            det_trunc, _ = r_trunc
            assert det_trunc.areas_commits_scanned == 2
            assert det_trunc.areas_truncated is True
            assert [a.path for a in det_trunc.areas] == ["main_dir"]
        finally:
            await svc_trunc.close_all()

        svc_exact = PulseIndexService(areas_max_commits=3)
        try:
            r_exact = await svc_exact.get_contributor_detail(
                location=location,
                context=context,
                contributor_ids=(alice_id,),
                scope=PulseScope.all,
                sync=True,
                state=state,
                served_ref="main",
            )
            assert r_exact is not None
            det_exact, _ = r_exact
            assert det_exact.areas_commits_scanned == 3
            assert det_exact.areas_truncated is False
            assert [a.path for a in det_exact.areas] == ["main_dir"]
        finally:
            await svc_exact.close_all()

    asyncio.run(check_shallow_truncation())

    # Part 3: Mixed email-less + email-ful primary commits under the same normalized key
    # (including across a fast-forward merge).
    mixed = _init_repo(tmp_path / "mixed")
    _commit(
        mixed,
        {"noaddr/a.txt": "1\n"},
        "carol without email",
        author_name="carol",
        author_email="",
        when="2024-12-01T10:00:00Z",
    )
    carol_id = contributor_id_for("carol", "")
    with _serving(mixed) as client:
        # Warm index before fast-forward.
        assert client.get(f"/api/git/contributor?id={carol_id}&sync=1").status_code == 200
        _commit(
            mixed,
            {"withaddr/b.txt": "2\n"},
            "carol with email",
            author_name="Carol",
            author_email="carol",
            when="2024-12-05T10:00:00Z",
        )
        r_inc = client.get(f"/api/git/contributor?id={carol_id}&sync=1")
        assert r_inc.status_code == 200
        det_inc = GitContributorDetailResponse.model_validate(r_inc.json())
        assert det_inc.contributor is not None
        assert det_inc.contributor.commits == 2
        assert {c.title for c in det_inc.recent_commits} == {
            "carol without email",
            "carol with email",
        }
        assert det_inc.areas_commits_scanned == 2
        assert {a.path for a in det_inc.areas} == {"noaddr", "withaddr"}

        _forget_everything()
        r_cold = client.get(f"/api/git/contributor?id={carol_id}&sync=1")
        assert r_cold.status_code == 200
        assert r_inc.json() == r_cold.json()


def test_coauthor_trailer_never_mutates_primary_is_bot_or_has_email(tmp_path: Path) -> None:
    """A3: Co-authored-by trailers cannot flip primary is_bot/has_email on pulse or contributors."""
    repo = _init_repo(tmp_path / "repo")
    _commit(
        repo,
        {"alice/a.py": "1\n"},
        "alice primary",
        author_name="Alice",
        author_email="alice@example.com",
        when="2024-12-01T10:00:00Z",
    )
    _commit(
        repo,
        {"carol/c.py": "1\n"},
        "carol email-less primary",
        author_name="carol",
        author_email="",
        when="2024-12-05T10:00:00Z",
    )
    _commit(
        repo,
        {"bob/b.py": "1\n"},
        (
            "bob commit with tricky trailers\n\n"
            "Co-authored-by: dependabot[bot] <alice@example.com>\n"
            "Co-authored-by: Someone <carol>\n"
            "Co-authored-by: renovate[bot] <renovate[bot]@users.noreply.github.com>\n"
        ),
        author_name="Bob",
        author_email="bob@example.com",
        when="2024-12-10T10:00:00Z",
    )

    alice_id = contributor_id_for("Alice", "alice@example.com")
    carol_id = contributor_id_for("carol", "")
    renovate_id = contributor_id_for("renovate[bot]", "renovate[bot]@users.noreply.github.com")

    with _serving(repo) as client:
        # 1. /api/git/pulse keeps Alice strictly human (is_bot=False).
        pulse = GitPulseResponse.model_validate(
            client.get("/api/git/pulse?sync=1&now=1735689600").json()
        )
        alice_pulse = next(c for c in pulse.top_contributors if c.id == alice_id)
        assert alice_pulse.is_bot is False
        assert alice_pulse.actor is not None and alice_pulse.actor.is_bot is False

        # 2. /api/git/contributors?include_bots=0 keeps Alice (both with & without coauthors)
        #    while filtering out co-author-only renovate[bot].
        no_bots_primary = GitContributorsResponse.model_validate(
            client.get(
                "/api/git/contributors?include_bots=0&include_coauthors=0&sync=1&now=1735689600"
            ).json()
        )
        assert alice_id in {r.id for r in no_bots_primary.rows}
        assert carol_id in {r.id for r in no_bots_primary.rows}

        no_bots_co = GitContributorsResponse.model_validate(
            client.get(
                "/api/git/contributors?include_bots=0&include_coauthors=1&sync=1&now=1735689600"
            ).json()
        )
        no_bots_co_by_id = {r.id: r for r in no_bots_co.rows}
        assert alice_id in no_bots_co_by_id
        assert no_bots_co_by_id[alice_id].is_bot is False
        assert no_bots_co_by_id[alice_id].coauthored_commits == 1
        assert renovate_id not in no_bots_co_by_id

        with_bots_co = GitContributorsResponse.model_validate(
            client.get(
                "/api/git/contributors?include_bots=1&include_coauthors=1&sync=1&now=1735689600"
            ).json()
        )
        with_bots_by_id = {r.id: r for r in with_bots_co.rows}
        assert with_bots_by_id[renovate_id].is_bot is True
        assert with_bots_by_id[renovate_id].commits == 0
        assert with_bots_by_id[renovate_id].coauthored_commits == 1

        # 3. Carol's detail stays email-less (email=None) and still finds her primary commit/areas.
        r_carol = client.get(f"/api/git/contributor?id={carol_id}&include_identities=1&sync=1")
        assert r_carol.status_code == 200
        carol_det = GitContributorDetailResponse.model_validate(r_carol.json())
        assert carol_det.contributor is not None
        assert carol_det.contributor.commits == 1
        assert carol_det.contributor.coauthored_commits == 1
        assert carol_det.contributor.identities[0].email is None
        assert [c.title for c in carol_det.recent_commits] == ["carol email-less primary"]
        assert [a.path for a in carol_det.areas] == ["carol"]

        # 4. Alice's detail stays human (is_bot=False); co-author-only renovate detail is is_bot=True.
        alice_det = GitContributorDetailResponse.model_validate(
            client.get(f"/api/git/contributor?id={alice_id}&sync=1").json()
        )
        assert alice_det.contributor is not None and alice_det.contributor.is_bot is False
        renovate_det = GitContributorDetailResponse.model_validate(
            client.get(f"/api/git/contributor?id={renovate_id}&include_identities=1&sync=1").json()
        )
        assert renovate_det.contributor is not None
        assert renovate_det.contributor.is_bot is True
        assert (
            renovate_det.contributor.identities[0].email == "renovate[bot]@users.noreply.github.com"
        )

        # 5. Fast-forward adding another spoofed bot trailer matches cold walk bit-for-bit.
        _commit(
            repo,
            {"bob/b2.py": "2\n"},
            "bob 2\n\nCo-authored-by: dependabot[bot] <alice@example.com>\n",
            author_name="Bob",
            author_email="bob@example.com",
            when="2024-12-15T10:00:00Z",
        )
        r_inc = client.get(
            "/api/git/contributors?include_bots=1&include_coauthors=1&sync=1&now=1735689600"
        )
        _forget_everything()
        r_cold = client.get(
            "/api/git/contributors?include_bots=1&include_coauthors=1&sync=1&now=1735689600"
        )
        assert r_inc.json() == r_cold.json()
        assert next(r for r in r_inc.json()["rows"] if r["id"] == alice_id)["is_bot"] is False


def test_contributor_detail_truncated_other_index_omits_cross_scope_counts(
    tmp_path: Path,
) -> None:
    """A4: Truncated other_index never fabricates commits_all < commits_default."""
    repo = _init_repo(tmp_path / "repo")
    for idx in range(3):
        _commit(
            repo,
            {f"main/m{idx}.txt": f"{idx}\n"},
            f"alice main {idx}",
            author_name="Alice",
            author_email="alice@example.com",
            when=f"2024-11-0{idx + 1}T10:00:00Z",
        )
    _git(repo, "checkout", "-q", "-b", "side")
    for idx in range(5):
        _commit(
            repo,
            {f"side/s{idx}.txt": f"{idx}\n"},
            f"bob side {idx}",
            author_name="Bob",
            author_email="bob@example.com",
            when=f"2024-12-0{idx + 1}T10:00:00Z",
        )
    _git(repo, "checkout", "-q", "main")

    alice_id = contributor_id_for("Alice", "alice@example.com")
    bob_id = contributor_id_for("Bob", "bob@example.com")

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context, _ = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)
        service = PulseIndexService(max_commits=5)
        try:
            # Warm scope=all first: truncated at 5 newest commits (all Bob, 0 Alice).
            all_lookup = await service.get_index(
                location=location,
                context=context,
                scope=PulseScope.all,
                sync=True,
                state=state,
                served_ref="main",
            )
            assert all_lookup.index is not None and all_lookup.index.truncated is True
            assert service.ready_generation(location.identity, PulseScope.all, state) is None
            assert (
                service.cross_scope_generation(location.identity, PulseScope.default, state) == ""
            )

            # Serving scope=default (untruncated) MUST leave commits_all=None, never 0!
            res_def = await service.get_contributor_detail(
                location=location,
                context=context,
                contributor_ids=(alice_id,),
                scope=PulseScope.default,
                sync=True,
                state=state,
                served_ref="main",
            )
            assert res_def is not None
            det_def, used_other_def = res_def
            assert det_def.progress.truncated is False
            assert det_def.contributor is not None
            assert det_def.contributor.commits_default == 3
            assert det_def.contributor.commits_all is None
            assert used_other_def == ""

            # Reverse direction: scope=all (truncated) MUST NOT combine with untruncated default.
            assert (
                service.ready_generation(location.identity, PulseScope.default, state) is not None
            )
            assert service.cross_scope_generation(location.identity, PulseScope.all, state) == ""
            res_all = await service.get_contributor_detail(
                location=location,
                context=context,
                contributor_ids=(bob_id,),
                scope=PulseScope.all,
                sync=True,
                state=state,
                served_ref="main",
            )
            assert res_all is not None
            det_all, used_other_all = res_all
            assert det_all.progress.truncated is True
            assert det_all.contributor is not None
            assert det_all.contributor.commits_all == 5
            assert det_all.contributor.commits_default is None
            assert used_other_all == ""
        finally:
            await service.close_all()

    asyncio.run(scenario())

    # Route-level check: ETag / 304 hits cleanly when scope=all is truncated under a small cap.
    small_service = PulseIndexService(max_commits=5)
    try:
        with (
            _serving(repo) as client,
            mock.patch.object(pulse_module, "current_pulse_service", return_value=small_service),
        ):
            # Import routes module to patch its bound reference too.
            from metabrowser.git import routes as git_routes

            with mock.patch.object(git_routes, "current_pulse_service", return_value=small_service):
                r_all = client.get(f"/api/git/contributor?id={bob_id}&scope=all&sync=1")
                assert r_all.status_code == 200
                assert r_all.json()["progress"]["truncated"] is True
                assert r_all.json()["contributor"]["commits_default"] is None

                r_def = client.get(f"/api/git/contributor?id={alice_id}&scope=default&sync=1")
                assert r_def.status_code == 200
                assert r_def.json()["progress"]["truncated"] is False
                assert r_def.json()["contributor"]["commits_default"] == 3
                assert r_def.json()["contributor"]["commits_all"] is None
                etag_def = r_def.headers["etag"]

                r_def_304 = client.get(
                    f"/api/git/contributor?id={alice_id}&scope=default&sync=1",
                    headers={"If-None-Match": etag_def},
                )
                assert r_def_304.status_code == 304

                etag_all = r_all.headers["etag"]
                r_all_304 = client.get(
                    f"/api/git/contributor?id={bob_id}&scope=all&sync=1",
                    headers={"If-None-Match": etag_all},
                )
                assert r_all_304.status_code == 304
    finally:
        asyncio.run(small_service.close_all())


def test_contributor_detail_cancels_sibling_task_and_reaps_child_on_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A5: Failing recent_commits cancels sibling areas task and reaps its subprocess."""
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, {"src/a.py": "1\n"}, "c1", when="2024-12-10T10:00:00Z")
    alice_id = contributor_id_for("Alice", "alice@example.com")

    async def scenario() -> None:
        location = GitLocation.filesystem(repo)
        context, _ = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)
        service = PulseIndexService()
        try:
            # Warm the index first so get_contributor_detail goes straight to TaskGroup.
            warm = await service.get_index(
                location=location,
                context=context,
                scope=PulseScope.default,
                sync=True,
                state=state,
                served_ref="main",
            )
            assert warm.index is not None

            # 1. Verify sibling coroutine is cancelled and awaited before error propagates.
            areas_started = asyncio.Event()
            areas_cancelled = False
            areas_exited = False

            async def failing_recent(*_args: Any, **_kwargs: Any) -> Any:
                await areas_started.wait()
                raise GitTimeoutError("recent commits timed out")

            async def hanging_areas(*_args: Any, **_kwargs: Any) -> Any:
                nonlocal areas_cancelled, areas_exited
                areas_started.set()
                try:
                    await asyncio.sleep(30)
                except asyncio.CancelledError:
                    areas_cancelled = True
                    raise
                finally:
                    areas_exited = True

            with monkeypatch.context() as mp:
                mp.setattr(pulse_module, "_read_contributor_recent_commits", failing_recent)
                mp.setattr(pulse_module, "_read_contributor_areas", hanging_areas)
                with pytest.raises(GitTimeoutError, match="recent commits timed out"):
                    await service.get_contributor_detail(
                        location=location,
                        context=context,
                        contributor_ids=(alice_id,),
                        scope=PulseScope.default,
                        sync=True,
                        state=state,
                        served_ref="main",
                    )
            assert areas_cancelled is True
            assert areas_exited is True

            # 2. Verify a real child subprocess owned by _read_contributor_areas is killed & reaped.
            spawned_procs: list[asyncio.subprocess.Process] = []
            proc_ready = asyncio.Event()

            async def slow_spawn(
                args: Any, _loc: Any, **_kwargs: Any
            ) -> asyncio.subprocess.Process:
                if "--name-only" in args:
                    proc = await asyncio.create_subprocess_exec(
                        sys.executable,
                        "-c",
                        "import time; time.sleep(30)",
                        stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                    spawned_procs.append(proc)
                    proc_ready.set()
                    return proc
                await proc_ready.wait()
                raise GitTimeoutError("recent spawn timed out")

            with monkeypatch.context() as mp:
                mp.setattr(pulse_module, "spawn_git_at", slow_spawn)
                with pytest.raises(GitTimeoutError, match="recent spawn timed out"):
                    await service.get_contributor_detail(
                        location=location,
                        context=context,
                        contributor_ids=(alice_id,),
                        scope=PulseScope.default,
                        sync=True,
                        state=state,
                        served_ref="main",
                    )
            assert len(spawned_procs) == 1
            assert spawned_procs[0].returncode is not None
        finally:
            await service.close_all()

    asyncio.run(scenario())

    # 3. Verify HTTP 504 git_timeout mapping stays intact through api_git_contributor.
    with _serving(repo) as client:
        assert client.get("/api/git/contributors?sync=1&now=1735689600").status_code == 200
        with monkeypatch.context() as mp:

            async def boom(*_args: Any, **_kwargs: Any) -> Any:
                raise GitTimeoutError("recent timed out")

            mp.setattr(pulse_module, "_read_contributor_recent_commits", boom)
            resp = client.get(f"/api/git/contributor?id={alice_id}&sync=1")
            assert resp.status_code == 504
            assert resp.json()["detail"] == "git command timed out"


def test_splice_first_parent_chain_fast_forward_deeper_join_and_no_eager_dict() -> None:
    """A6: _splice_first_parent_chain avoids O(N) dict allocation and handles deeper joins."""
    # 100k synthetic SHA-1 OIDs (2.0 MiB packed bytes + 0.8 MiB array('q')).
    count = 100_000
    old_oids = b"".join(i.to_bytes(20, "big") for i in range(1, count + 1))
    old_ts = array.array("q", range(count, 0, -1))
    old_head = (1).to_bytes(20, "big").hex()
    new_tip = (count + 10).to_bytes(20, "big").hex()
    delta = {new_tip: (old_head, count + 10)}

    tracemalloc.start()
    try:
        before_cur, _ = tracemalloc.get_traced_memory()
        tracemalloc.reset_peak()
        spliced = pulse_module._splice_first_parent_chain(
            new_tip, delta, old_oids, old_ts, True, object_format="sha1"
        )
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert spliced is not None
    combined_oids, combined_ts, complete = spliced
    assert complete is True
    assert len(combined_ts) == count + 1
    assert len(combined_oids) == (count + 1) * 20
    assert combined_oids[:20].hex() == new_tip
    assert combined_oids[20:40].hex() == old_head
    # Output buffers alone are ~2.8 MiB; old eager 100k dict added ~10 MiB transient peak.
    assert peak - before_cur < 6 * 1024 * 1024

    # Deeper join with an intentional unaligned false-positive byte match before aligned pos=2.
    target_oid = bytes([0xAA] * 10 + [0xBB] * 10)
    oid0 = bytes([0x11] * 10 + [0xAA] * 10)
    oid1 = bytes(
        [0xBB] * 10 + [0x22] * 10
    )  # bytes 10..29 of oid0+oid1 equal target_oid (unaligned!)
    packed = oid0 + oid1 + target_oid
    assert packed.find(target_oid) == 10
    assert pulse_module._find_packed_oid(packed, target_oid, 20) == 2

    deep_tip = bytes([0xCC] * 20).hex()
    deep_res = pulse_module._splice_first_parent_chain(
        deep_tip,
        {deep_tip: (target_oid.hex(), 999)},
        packed,
        array.array("q", [300, 200, 100]),
        False,
        object_format="sha1",
    )
    assert deep_res is not None
    d_oids, d_ts, d_complete = deep_res
    assert d_complete is False
    assert d_oids == bytes.fromhex(deep_tip) + target_oid
    assert list(d_ts) == [999, 100]

    # Off-spine join returns None (triggers cold-walk fallback).
    missing_parent = bytes([0xDD] * 20).hex()
    assert (
        pulse_module._splice_first_parent_chain(
            deep_tip,
            {deep_tip: (missing_parent, 999)},
            packed,
            array.array("q", [300, 200, 100]),
            True,
            object_format="sha1",
        )
        is None
    )

    # SHA-256 (32-byte stride) deeper join.
    sha256_target = bytes([0x55] * 32)
    sha256_old = bytes([0x44] * 32) + sha256_target
    sha256_tip = bytes([0x66] * 32).hex()
    sha256_res = pulse_module._splice_first_parent_chain(
        sha256_tip,
        {sha256_tip: (sha256_target.hex(), 500)},
        sha256_old,
        array.array("q", [400, 300]),
        True,
        object_format="sha256",
    )
    assert sha256_res is not None
    assert sha256_res[0] == bytes.fromhex(sha256_tip) + sha256_target
    assert list(sha256_res[1]) == [500, 300]


def test_pulse_index_from_json_dict_strict_validation_and_areas_output_too_large(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A7: Strict PulseIndex.from_json_dict validation and GitOutputTooLargeError -> too_costly."""
    repo = _init_repo(tmp_path / "repo")
    _commit(repo, {"src/a.py": "1\n"}, "c1", when="2024-12-10T10:00:00Z")
    alice_id = contributor_id_for("Alice", "alice@example.com")

    async def check_from_json_dict() -> None:
        location = GitLocation.filesystem(repo)
        context, _ = await git_repo.repo_info(location)
        assert context is not None
        state = await ref_state_module.ref_state(location)
        service = PulseIndexService()
        try:
            lookup = await service.get_index(
                location=location,
                context=context,
                scope=PulseScope.default,
                sync=True,
                state=state,
                served_ref="main",
            )
            assert lookup.index is not None
            valid = lookup.index.to_json_dict()

            # Reject missing, unknown, or non-string object_format.
            missing_fmt = dict(valid)
            missing_fmt.pop("object_format")
            with pytest.raises(ValueError, match="object_format"):
                PulseIndex.from_json_dict(missing_fmt)
            for bad_fmt in ("md5", "", 123, None):
                with pytest.raises(ValueError, match="object_format"):
                    PulseIndex.from_json_dict(dict(valid, object_format=bad_fmt))

            # Reject non-string or misaligned first_parent_oids.
            with pytest.raises(ValueError, match="first_parent_oids"):
                PulseIndex.from_json_dict(dict(valid, first_parent_oids=123))
            with pytest.raises(ValueError, match="first_parent_oids"):
                PulseIndex.from_json_dict(dict(valid, first_parent_oids="aa" * 19))

            # Reject mismatched commit parallel column lengths.
            with pytest.raises(ValueError, match="commit column"):
                PulseIndex.from_json_dict(dict(valid, commit_authors=[]))
            with pytest.raises(ValueError, match="commit column"):
                PulseIndex.from_json_dict(dict(valid, commit_is_merge=[]))
            with pytest.raises(ValueError, match="coauthor"):
                PulseIndex.from_json_dict(dict(valid, coauthor_commit_indices=[0]))

            # Reject out-of-range author / commit indices.
            with pytest.raises(ValueError, match="commit_authors"):
                PulseIndex.from_json_dict(dict(valid, commit_authors=[99]))
            with pytest.raises(ValueError, match="coauthor_commit_indices"):
                PulseIndex.from_json_dict(
                    dict(valid, coauthor_commit_indices=[99], coauthor_author_indices=[0])
                )
            with pytest.raises(ValueError, match="latest_commit"):
                bad_latest = dict(valid["latest_commit"], author_idx=99)
                PulseIndex.from_json_dict(dict(valid, latest_commit=bad_latest))
        finally:
            await service.close_all()

    asyncio.run(check_from_json_dict())

    # GitOutputTooLargeError during _read_contributor_areas maps to "too_costly" (never "git_failed")
    # and skips route memoization.
    with _serving(repo) as client:
        assert client.get("/api/git/contributors?sync=1&now=1735689600").status_code == 200
        GIT_ANSWERS.clear()

        # 1. Natural overflow inside _stream_git_nul_tokens via a tiny max_bytes policy.
        tiny_policy = git_process.GitProcessPolicy(
            name=git_process.READ_POLICY.name,
            timeout_s=git_process.READ_POLICY.timeout_s,
            max_bytes=8,
            stdin=git_process.READ_POLICY.stdin,
            child_umask=git_process.READ_POLICY.child_umask,
            isolate_user_config=git_process.READ_POLICY.isolate_user_config,
            no_lazy_fetch=git_process.READ_POLICY.no_lazy_fetch,
        )
        with monkeypatch.context() as mp:
            mp.setattr(GitLocation, "read_policy", property(lambda _self: tiny_policy))
            r_natural = client.get(f"/api/git/contributor?id={alice_id}&sync=1")
            assert r_natural.status_code == 200
            det_natural = GitContributorDetailResponse.model_validate(r_natural.json())
            assert det_natural.areas == ()
            assert det_natural.areas_commits_scanned == 0
            assert det_natural.areas_unavailable_reason == "too_costly"
            assert "etag" not in {k.lower() for k in r_natural.headers}
            assert len(GIT_ANSWERS) == 0

        # 2. Explicit GitOutputTooLargeError raised from spawn_git_at also maps to "too_costly".
        real_spawn = pulse_module.spawn_git_at

        async def overflow_areas(args: Any, loc: Any, **kwargs: Any) -> Any:
            if "--name-only" in args:
                raise GitOutputTooLargeError("simulated 32 MiB overflow")
            return await real_spawn(args, loc, **kwargs)

        with monkeypatch.context() as mp:
            mp.setattr(pulse_module, "spawn_git_at", overflow_areas)
            r_exc = client.get(f"/api/git/contributor?id={alice_id}&sync=1")
            assert r_exc.status_code == 200
            assert r_exc.json()["areas_unavailable_reason"] == "too_costly"
            assert "etag" not in {k.lower() for k in r_exc.headers}
