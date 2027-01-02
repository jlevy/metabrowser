"""Layer 5B tests: trust-profile-safe HTTP caching (R27) and atomic pull-timeline split (R23)."""

from __future__ import annotations

import asyncio
import os
import subprocess
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx2 import ASGITransport, AsyncClient
from starlette.testclient import TestClient

from metabrowser import network_cause, server
from metabrowser.builtin_plugins.github import gh_budget, pull_timeline, pulls
from metabrowser.builtin_plugins.github.gh import GhError
from metabrowser.builtin_plugins.github.pull_record import (
    PullRecord,
    read_pull_record,
    write_pull_record,
)
from metabrowser.builtin_plugins.github.served_pull import ServedPulls
from metabrowser.cache.acquire import acquire_source
from metabrowser.cache.repository_store import open_revision
from metabrowser.cache.served_mirror import StoreMirror
from metabrowser.cache.urls import RepositorySelection
from metabrowser.capabilities import DEFAULT_CAPABILITIES, Capabilities, set_capabilities
from metabrowser.connectivity import bind_connectivity, connectivity_coordinator
from metabrowser.git import repo as git_repo
from metabrowser.git.process import detect_git_version, repository_store_target
from metabrowser.git.tree_source import GitPath, GitRevisionSubject, git_revision_subject
from metabrowser.mirror_refresh import drain_refreshes, refresh_coordinator, serve_mirror
from metabrowser.settings import TEXT_PREVIEW_REQUEST_MAX_BYTES
from metabrowser.source import attach_subject, reset_source_session
from tests.fault_injector import DualClock, fault_injection
from tests.git_pin_harness import fast_import_store, git_env
from tests.github_pull_fixture import CANONICAL, FETCHED_AT, Origin, blob_path, scenario
from tests.github_pulls_support import (
    SOURCE,
)
from tests.github_pulls_support import (
    pub_JSON as _JSON,
)
from tests.github_pulls_support import (
    pub_read as _read,
)
from tests.github_pulls_support import (
    pub_Stand as _Stand,
)
from tests.github_pulls_support import (
    pub_timeline_page as _timeline_page,
)
from tests.github_pulls_support import (
    pub_TIMELINE_REFRESH_ROUTE as _TIMELINE_REFRESH_ROUTE,
)
from tests.github_pulls_support import (
    pub_TIMELINE_ROUTE as _TIMELINE_ROUTE,
)
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="the fake gh is a POSIX script"),
]

_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _wire(raw: bytes) -> str:
    return GitPath(tuple(raw.split(b"/"))).to_wire()


@asynccontextmanager
async def _pinned_client(
    store: Path, commit: str
) -> AsyncGenerator[tuple[AsyncClient, GitRevisionSubject]]:
    subject = await git_revision_subject(
        target=repository_store_target(git_dir=store),
        commit_oid=commit,
        store_identity=f"test:{store.name}",
        max_blob_bytes=TEXT_PREVIEW_REQUEST_MAX_BYTES,
    )
    attach_subject(subject)
    try:
        async with server.app.router.lifespan_context(server.app):
            transport = ASGITransport(app=server.app)
            async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
                yield client, subject
    finally:
        await subject.aclose()
        reset_source_session()


async def _drain() -> None:
    await drain_refreshes(server.app, timeout_s=5.0)


@contextmanager
def _serve_layer5_pull(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> Generator[tuple[_Stand, TestClient]]:
    """Acquire and serve a pinned pull mirror without registering in ADMITTED_GIT_TESTS."""

    home = tmp_path / "home"
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(home))
    version, _raw = detect_git_version()
    assert version is not None
    monkeypatch.setattr("metabrowser.cache.acquire.require_acquisition_git", lambda: version)
    monkeypatch.setattr("metabrowser.cache.update.require_acquisition_git", lambda: version)
    local = pull_origin.url
    monkeypatch.setattr(
        "metabrowser.cache.acquire.remote_url_for",
        lambda source: local if source.normalized == CANONICAL else source.normalized,  # pyright: ignore[reportUnknownLambdaType, reportUnknownMemberType]
    )
    monkeypatch.setattr(pulls, "utc_now", lambda: FETCHED_AT)
    stand = _Stand(pull_origin, None, tmp_path, monkeypatch)  # pyright: ignore[reportArgumentType]
    stand.answer(scenario(pull_origin))
    stand.published = asyncio.run(acquire_source(SOURCE, home=home))
    stand.calls()
    stand.refresh(7)
    selected = replace(SOURCE, selection=RepositorySelection(kind="pull-request", pull_request=7))
    published = replace(stand.published, source=selected)

    async def _pin() -> GitRevisionSubject:
        subject = await open_revision(
            home=published.home,
            store_key=published.store_key,
            commit_oid=pull_origin["fork_head"],
            store_identity=published.store_id,
            ref="refs/pull/7/head",
        )
        await subject.aclose()
        return subject

    attach_subject(asyncio.run(_pin()))
    serve_mirror(
        StoreMirror.from_published(published),
        pull_request=7,
        pull_requests=ServedPulls(published),
    )
    git_repo.clear_repo_cache()
    try:
        with TestClient(server.app) as client:
            yield stand, client
    finally:
        serve_mirror(None)
        git_repo.clear_repo_cache()
        reset_source_session()


def _git(store: Path, tmp_path: Path, *args: str, data: bytes = b"") -> str:
    result = subprocess.run(
        ["git", "--git-dir", str(store), *args],
        env=git_env(tmp_path),
        input=data,
        capture_output=True,
        check=True,
    )
    return result.stdout.decode().strip()


def _commit_with_files(store: Path, tmp_path: Path, parent: str, files: dict[str, bytes]) -> str:
    entries: list[str] = []
    for name, content in sorted(files.items()):
        oid = _git(store, tmp_path, "hash-object", "-w", "--stdin", data=content)
        entries.append(f"100644 blob {oid}\t{name}\n")
    tree = _git(store, tmp_path, "mktree", data="".join(entries).encode())
    return _git(
        store,
        tmp_path,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.com",
        "commit-tree",
        tree,
        "-p",
        parent,
        data=b"next commit\n",
    )


# ── R27: Pinned Git revision content routes ───────────────────────────────────


def test_git_revision_content_routes_emit_private_revalidating_etags_and_304(
    tmp_path: Path,
) -> None:
    """Every pinned Git content route emits a scoped ETag with private, no-cache (never
    immutable on /raw), returns 304 on exact If-None-Match, refuses wildcard *, and moves
    its ETag when OID, store_tag, or query parameters change."""

    store, first_commit = fast_import_store(
        tmp_path,
        {
            b"README.md": b"# First revision\n\nHello world.\n",
            b"pic.png": _PNG,
        },
    )
    second_commit = _commit_with_files(
        store,
        tmp_path,
        first_commit,
        {
            "README.md": b"# Second revision\n\nUpdated body.\n",
            "pic.png": _PNG + b"\x00",
        },
    )
    readme_wire = _wire(b"README.md")
    png_wire = _wire(b"pic.png")

    async def _run() -> None:
        routes: list[tuple[str, dict[str, str], dict[str, str]]] = [
            ("/raw", {"path": png_wire}, {"path": readme_wire}),
            ("/api/file", {"path": readme_wire}, {"path": readme_wire, "metadata": "1"}),
            ("/api/tree", {"depth": "1"}, {"depth": "2"}),
            ("/api/rollup", {"depth": "1"}, {"depth": "2"}),
            ("/api/kpress/render", {"path": readme_wire}, {"path": readme_wire, "toc": "off"}),
        ]
        first_etags: dict[str, str] = {}
        async with _pinned_client(store, first_commit) as (client, _subject):
            for path, params, alt_params in routes:
                res = await client.get(path, params=params)
                assert res.status_code == 200, (path, res.text)
                cc = res.headers["cache-control"]
                assert cc == "private, no-cache", (path, cc)
                assert "immutable" not in cc, (path, cc)
                etag = res.headers["etag"]
                assert etag.startswith('"') and etag.endswith('"')
                first_etags[path] = etag

                # Exact If-None-Match -> 304 Not Modified with ETag + private, no-cache.
                not_mod = await client.get(path, params=params, headers={"if-none-match": etag})
                assert not_mod.status_code == 304, path
                assert not_mod.headers["etag"] == etag
                assert not_mod.headers["cache-control"] == "private, no-cache"
                assert not_mod.content == b""

                # Wildcard * MUST NOT match (wildcard=False trust-profile invariant).
                star = await client.get(path, params=params, headers={"if-none-match": "*"})
                assert star.status_code == 200, path

                # Different query parameters MUST produce a distinct ETag.
                alt = await client.get(path, params=alt_params)
                assert alt.status_code == 200, path
                assert alt.headers["etag"] != etag, path

            # POST /api/kpress/render on a pinned revision NEVER sets an ETag.
            post_res = await client.post(
                "/api/kpress/render",
                json={"path": readme_wire, "source_text": "# Override\n"},
            )
            assert post_res.status_code == 200
            assert "etag" not in post_res.headers

            # Editing store info/attributes changes store_tag, moving every route's ETag.
            attrs = store / "info" / "attributes"
            attrs.parent.mkdir(parents=True, exist_ok=True)
            attrs.write_text("*.md -diff\n", encoding="utf-8")
            for path, params, _alt in routes:
                moved = await client.get(
                    path, params=params, headers={"if-none-match": first_etags[path]}
                )
                assert moved.status_code == 200, path
                assert moved.headers["etag"] != first_etags[path], path

        # Moving the pin to a new commit at the exact same URL MUST invalidate the ETag.
        async with _pinned_client(store, second_commit) as (client, _subject):
            for path, params, _alt in routes:
                moved = await client.get(
                    path, params=params, headers={"if-none-match": first_etags[path]}
                )
                assert moved.status_code == 200, path
                assert moved.headers["etag"] != first_etags[path], path

    asyncio.run(_run())


# ── R27: Filesystem GET /api/kpress/render ETag isolation ─────────────────────


def test_filesystem_kpress_render_get_etag_isolates_untrusted_and_raw_versions(
    tmp_path: Path,
) -> None:
    """GET /api/kpress/render emits ETag + 304, varies across active_content (--untrusted)
    and embedded raw_versions, while POST /api/kpress/render never emits an ETag."""

    img = tmp_path / "diagram.png"
    img.write_bytes(_PNG)
    doc = tmp_path / "guide.md"
    doc.write_text("# Guide\n\n![chart](diagram.png)\n", encoding="utf-8")
    server._set_root_dir(tmp_path)
    client = TestClient(server.app)

    set_capabilities(DEFAULT_CAPABILITIES)
    try:
        trusted = client.get("/api/kpress/render", params={"path": "guide.md"})
        assert trusted.status_code == 200
        assert trusted.headers["cache-control"] == "no-cache"
        trusted_etag = trusted.headers["etag"]
        assert trusted.json()["raw_versions"]["diagram.png"]

        # Matching If-None-Match -> 304; wildcard * -> 200.
        assert (
            client.get(
                "/api/kpress/render",
                params={"path": "guide.md"},
                headers={"if-none-match": trusted_etag},
            ).status_code
            == 304
        )
        assert (
            client.get(
                "/api/kpress/render",
                params={"path": "guide.md"},
                headers={"if-none-match": "*"},
            ).status_code
            == 200
        )

        # POST /api/kpress/render MUST NEVER emit an ETag.
        post_res = client.post(
            "/api/kpress/render",
            json={"path": "guide.md", "source_text": "# Override\n"},
        )
        assert post_res.status_code == 200
        assert "etag" not in post_res.headers

        # Modifying the embedded image moves raw_versions -> ETag changes, never stale 304!
        img.write_bytes(_PNG + b"\x00\x01\x02")
        updated_img = client.get(
            "/api/kpress/render",
            params={"path": "guide.md"},
            headers={"if-none-match": trusted_etag},
        )
        assert updated_img.status_code == 200
        assert updated_img.headers["etag"] != trusted_etag
        after_img_etag = updated_img.headers["etag"]

        # Switching to --untrusted (active_content=False) MUST change the ETag!
        set_capabilities(Capabilities(active_content=False, mutations=False))
        untrusted = client.get(
            "/api/kpress/render",
            params={"path": "guide.md"},
            headers={"if-none-match": after_img_etag},
        )
        assert untrusted.status_code == 200
        assert untrusted.headers["etag"] != after_img_etag
        assert (
            client.get(
                "/api/kpress/render",
                params={"path": "guide.md"},
                headers={"if-none-match": untrusted.headers["etag"]},
            ).status_code
            == 304
        )
    finally:
        set_capabilities(DEFAULT_CAPABILITIES)


# ── R27: GitHub plugin ETag & no-store invariants ─────────────────────────────


def test_github_routes_emit_etags_and_preserve_polled_no_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """pull-markdown, pull-rendered-diff, guided-review, pull-size, and admitted pull-image
    return ETag + private, no-cache + 304; JS-polled GitHub JSON routes preserve no-store + ETag."""

    with _serve_layer5_pull(tmp_path, monkeypatch, pull_origin) as (stand, client):
        _assert_github_routes_etags(stand, client)


def _assert_github_routes_etags(stand: _Stand, client: TestClient) -> None:
    record = stand.refresh(7)
    assert record.comparison is not None

    # Create a head commit containing a raster PNG and a changed Markdown file for rendered diff.
    png_oid = _git(
        stand.published.git_dir, stand.tmp_path, "hash-object", "-w", "--stdin", data=_PNG
    )
    md_oid = _git(
        stand.published.git_dir,
        stand.tmp_path,
        "hash-object",
        "-w",
        "--stdin",
        data=b"# Doc\n\nUpdated paragraph.\n",
    )
    tree_listing = f"100644 blob {png_oid}\timage.png\n100644 blob {md_oid}\tdocs.md\n"
    tree = _git(stand.published.git_dir, stand.tmp_path, "mktree", data=tree_listing.encode())
    head = _git(
        stand.published.git_dir,
        stand.tmp_path,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.com",
        "commit-tree",
        tree,
        "-p",
        record.comparison.head,
        data=b"add image and doc\n",
    )
    write_pull_record(
        stand.published.home,
        stand.published.slug,
        record.model_copy(
            update={"comparison": record.comparison.model_copy(update={"head": head})}
        ),
        store_id=stand.published.store_id,
    )

    pull_resp = client.get("/api/plugin/github/pull", params={"number": 7})
    assert pull_resp.status_code == 200
    assert pull_resp.headers["cache-control"] == "no-store" and "etag" in pull_resp.headers
    env = pull_resp.json()

    # JS-polled JSON routes preserve Cache-Control: no-store + ETag.
    for polled_route in (
        "/api/plugin/github/pulls?state=all",
        "/api/plugin/github/stacks",
        "/api/plugin/github/labels",
        "/api/plugin/github/repo-metadata",
        "/api/plugin/github/contributors",
        "/api/plugin/github/activity",
        "/api/plugin/github/releases",
    ):
        polled = client.get(polled_route)
        assert polled.status_code == 200, polled_route
        assert polled.headers["cache-control"] == "no-store", polled_route
        assert "etag" in polled.headers, polled_route

    # Find manifest file ID for docs.md from pull-comparison.
    comp = client.get(env["comparison_route"]).json()
    docs_file = next(
        entry["id"]
        for entry in comp["manifest"]["files"]
        if (entry.get("new") or entry.get("old"))["path"] == "docs.md"
    )

    # All five content/projection routes return ETag + private, no-cache + 304 on exact match.
    cached_routes = [
        "/api/plugin/github/pull-markdown?number=7&part=body",
        "/api/plugin/github/guided-review?number=7&step=1",
        f"{env['rendered_route']}&file={docs_file}",
        env["size_route"],
        f"{env['image_route']}&side=new&path={_wire(b'image.png')}",
    ]
    for route in cached_routes:
        first = client.get(route)
        assert first.status_code == 200, (route, first.text)
        assert first.headers["cache-control"] == "private, no-cache", route
        etag = first.headers["etag"]
        assert etag.startswith('"')
        second = client.get(route, headers={"if-none-match": etag})
        assert second.status_code == 304, route
        assert second.headers["etag"] == etag
        assert second.headers["cache-control"] == "private, no-cache"
        # Wildcard * must NOT match.
        assert client.get(route, headers={"if-none-match": "*"}).status_code == 200, route
        if "pull-image" in route:
            for sec in ("content-security-policy", "referrer-policy", "x-content-type-options"):
                assert sec in first.headers and sec in second.headers


# ── R23: Atomic pull-timeline split, offline safety, rate holds, partial pages ─


def test_pull_timeline_split_readonly_get_and_coordinator_refresh_with_partial_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """GET pull-timeline never spawns gh; POST pull-timeline-refresh runs through
    RefreshCoordinator, honors ConnectivityCoordinator & persisted rate holds, backs off
    exponentially, and persists page 1 with retryable=True when page 2 fails."""

    with _serve_layer5_pull(tmp_path, monkeypatch, pull_origin) as (stand, client):
        _assert_pull_timeline_split(stand, client, monkeypatch)


def _assert_pull_timeline_split(
    stand: _Stand, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    home, slug = stand.published.home, stand.published.slug
    record = read_pull_record(home, slug, 7)
    assert isinstance(record, PullRecord)
    revision = _read(client, 7).json()["record_revision"]
    ask = {"number": 7, "record_revision": revision}
    clock = DualClock(start_wall=datetime.now(UTC).replace(microsecond=0) + timedelta(minutes=1))
    monkeypatch.setattr(pulls, "utc_now", clock.now)
    pull_timeline.forget()
    gh_budget.forget()

    # 1. GET pull-timeline is 100% cache-only with zero gh spawns even under FaultInjector.
    coord = connectivity_coordinator(server.app)
    assert coord is not None
    with fault_injection(monkeypatch, clock=clock) as fi, bind_connectivity(coord):
        miss = client.get(_TIMELINE_ROUTE, params=ask)
        assert miss.status_code == 200
        assert miss.headers["cache-control"] == "no-store"
        assert miss.json()["state"] == "unavailable"
        assert miss.json()["refreshing"] is False
        etag = miss.headers["etag"]
        assert (
            client.get(_TIMELINE_ROUTE, params=ask, headers={"if-none-match": etag}).status_code
            == 304
        )
        fi.assert_zero_spawns("gh")

        # 2. Offline in ConnectivityCoordinator -> POST pull-timeline-refresh defers with 0 spawns!
        coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
        coord.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
        deferred = client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON)
        assert deferred.status_code == 200
        assert deferred.json()["refresh"] == "not_due"
        assert deferred.json()["timeline"]["hold"]["reason"] == "offline"
        assert deferred.json()["timeline"]["retryable"] is True
        fi.assert_zero_spawns("gh")

        # 3. Persisted rate hold -> POST pull-timeline-refresh defers even with retry=True!
        coord.record_success(network_cause.GITHUB_API_HOST)
        gh_budget.write_persisted_rate_hold(
            home,
            slug,
            resource="graphql",
            reset_at=(clock.now() + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            observed_at=clock.now(),
        )
        held = client.post(_TIMELINE_REFRESH_ROUTE, json={**ask, "retry": True}, headers=_JSON)
        assert held.status_code == 200
        assert held.json()["refresh"] == "not_due"
        assert held.json()["timeline"]["hold"]["reason"] == "rate_hold"
        fi.assert_zero_spawns("gh")

    # Expire rate hold so we can test coordinator job + partial page persistence.
    clock.advance(400)
    calls: list[str | None] = []
    fail_page_two: Exception | None = GhError("connection reset", state="network_error")

    async def graph(_query: str, variables: dict[str, Any], **_kwargs: Any) -> dict[str, Any]:
        cursor = variables["cursor"]
        calls.append(cursor)
        if cursor is None:
            return _timeline_page(
                record, [{"__typename": "IssueComment", "fullDatabaseId": "7"}], "page-two"
            )
        if fail_page_two is not None:
            raise fail_page_two
        return _timeline_page(record, [{"__typename": "IssueComment", "fullDatabaseId": "8"}], None)

    monkeypatch.setattr(pull_timeline, "gh_graphql", graph)
    assert client.portal is not None
    assert refresh_coordinator(server.app) is not None

    with bind_connectivity(coord):
        # 4. Page 1 succeeds, page 2 fails transiently -> partial prefix persisted with retryable=True!
        started = client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON)
        assert started.status_code == 202
        assert started.json()["refresh"] == "started"
        client.portal.call(_drain)

        partial = client.get(_TIMELINE_ROUTE, params=ask)
        assert partial.status_code == 200
        partial_json = partial.json()
        assert partial_json["state"] == "partial"
        assert partial_json["events"] == [{"kind": "comment", "id": "7"}]
        assert partial_json["retryable"] is True
        assert partial_json["hold"]["reason"] == "network_error"
        assert partial_json["last_refresh"]["outcome"] == "network_error"
        assert blob_path(home, slug, pull_timeline.PULL_TIMELINE_BLOB_KIND, "7") is not None

        # 5. Backoff holds automatic retries right away, then lifts after backoff / recovery!
        held_backoff = client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON)
        assert held_backoff.status_code == 200
        assert held_backoff.json()["refresh"] == "not_due"

        # Simulate server restart (clearing in-memory refresh states): disk STILL serves partial prefix!
        pull_timeline.forget()
        after_restart = client.get(_TIMELINE_ROUTE, params=ask).json()
        assert after_restart["state"] == "partial"
        assert after_restart["events"] == [{"kind": "comment", "id": "7"}]
        assert after_restart["retryable"] is True

        # 6. Now page 2 succeeds -> upgrades persisted partial atomically to complete!
        fail_page_two = None
        retry_start = client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON)
        assert retry_start.status_code == 202
        client.portal.call(_drain)

        final = client.get(_TIMELINE_ROUTE, params=ask).json()
        assert final["state"] == "complete"
        assert final["events"] == [
            {"kind": "comment", "id": "7"},
            {"kind": "comment", "id": "8"},
        ]
        assert "retryable" not in final
        assert final["hold"] is None
        assert final["last_refresh"]["outcome"] == "succeeded"

        # Once complete, further automatic POST refreshes return 200 not_due with zero new gh calls.
        before_calls = len(calls)
        done = client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON)
        assert done.status_code == 200
        assert done.json()["refresh"] == "not_due"
        assert len(calls) == before_calls


def test_timeline_refresh_midflight_revision_advance_never_strands_new_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """Advancing record_revision while rev1's timeline refresh runs starts rev2 cleanly
    (never joining rev1 or stranding rev2 in unavailable) and cancels superseded rev1."""

    with _serve_layer5_pull(tmp_path, monkeypatch, pull_origin) as (stand, client):
        home, slug = stand.published.home, stand.published.slug
        record1 = read_pull_record(home, slug, 7)
        assert isinstance(record1, PullRecord)
        rev1 = _read(client, 7).json()["record_revision"]
        clock = DualClock(
            start_wall=datetime.now(UTC).replace(microsecond=0) + timedelta(minutes=1)
        )
        monkeypatch.setattr(pulls, "utc_now", clock.now)
        pull_timeline.forget()
        gh_budget.forget()

        rev1_entered = asyncio.Event()
        rev1_cancelled = False
        rev1_release = asyncio.Event()
        record2_ref: list[PullRecord] = []

        async def graph(_query: str, variables: dict[str, Any], **_kwargs: Any) -> dict[str, Any]:
            nonlocal rev1_cancelled
            if not record2_ref:
                rev1_entered.set()
                try:
                    await rev1_release.wait()
                except asyncio.CancelledError:
                    rev1_cancelled = True
                    raise
                return _timeline_page(
                    record1, [{"__typename": "IssueComment", "fullDatabaseId": "7"}], None
                )
            return _timeline_page(
                record2_ref[0], [{"__typename": "IssueComment", "fullDatabaseId": "99"}], None
            )

        monkeypatch.setattr(pull_timeline, "gh_graphql", graph)
        coord = connectivity_coordinator(server.app)
        assert coord is not None and client.portal is not None

        with bind_connectivity(coord):
            first = client.post(
                _TIMELINE_REFRESH_ROUTE,
                json={"number": 7, "record_revision": rev1},
                headers=_JSON,
            )
            assert first.status_code == 202 and first.json()["refresh"] == "started"
            client.portal.call(rev1_entered.wait)

            # Advance the PR record to rev2 while rev1's timeline refresh is still in flight.
            updated = record1.model_copy(
                update={
                    "pull": record1.pull.model_copy(
                        update={
                            "title": f"{record1.pull.title} (revised)",
                            "updated_at": (clock.now() + timedelta(seconds=10)).strftime(
                                "%Y-%m-%dT%H:%M:%SZ"
                            ),
                        }
                    )
                }
            )
            write_pull_record(home, slug, updated, store_id=stand.published.store_id)
            record2_ref.append(updated)
            rev2 = _read(client, 7).json()["record_revision"]
            assert rev2 != rev1

            # GET for rev2 MUST NOT report rev1's in-flight job as refreshing rev2.
            before_rev2 = client.get(
                _TIMELINE_ROUTE, params={"number": 7, "record_revision": rev2}
            ).json()
            assert before_rev2["state"] == "unavailable"
            assert before_rev2["refreshing"] is False

            # POST for rev2 starts a fresh job for rev2 (never joins rev1) and cancels rev1.
            second = client.post(
                _TIMELINE_REFRESH_ROUTE,
                json={"number": 7, "record_revision": rev2},
                headers=_JSON,
            )
            assert second.status_code == 202 and second.json()["refresh"] == "started"
            client.portal.call(_drain)

            assert rev1_cancelled is True
            after_rev2 = client.get(
                _TIMELINE_ROUTE, params={"number": 7, "record_revision": rev2}
            ).json()
            assert after_rev2["state"] == "complete"
            assert after_rev2["refreshing"] is False
            assert after_rev2["events"] == [{"kind": "comment", "id": "99"}]


def test_persisted_partial_timeline_omits_retryable_after_non_retryable_terminal_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pull_origin: Origin
) -> None:
    """When a persisted partial prefix hits a non-retryable terminal error on retry,
    GET pull-timeline keeps the partial events but stops advertising retryable=True."""

    with _serve_layer5_pull(tmp_path, monkeypatch, pull_origin) as (stand, client):
        home, slug = stand.published.home, stand.published.slug
        record = read_pull_record(home, slug, 7)
        assert isinstance(record, PullRecord)
        revision = _read(client, 7).json()["record_revision"]
        ask = {"number": 7, "record_revision": revision}
        clock = DualClock(
            start_wall=datetime.now(UTC).replace(microsecond=0) + timedelta(minutes=1)
        )
        monkeypatch.setattr(pulls, "utc_now", clock.now)
        pull_timeline.forget()
        gh_budget.forget()

        mode = "transient_page2"

        async def graph(_query: str, variables: dict[str, Any], **_kwargs: Any) -> dict[str, Any]:
            if mode == "terminal":
                raise GhError("not authenticated", state="not_logged_in")
            if variables["cursor"] is None:
                return _timeline_page(
                    record, [{"__typename": "IssueComment", "fullDatabaseId": "7"}], "page-two"
                )
            raise GhError("connection reset", state="network_error")

        monkeypatch.setattr(pull_timeline, "gh_graphql", graph)
        coord = connectivity_coordinator(server.app)
        assert coord is not None and client.portal is not None

        with bind_connectivity(coord):
            # 1. Persist retryable partial prefix (page 1 succeeded, page 2 network_error).
            first = client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON)
            assert first.status_code == 202
            client.portal.call(_drain)
            partial = client.get(_TIMELINE_ROUTE, params=ask).json()
            assert partial["state"] == "partial"
            assert partial["retryable"] is True
            assert partial["events"] == [{"kind": "comment", "id": "7"}]

            # 2. Explicit retry hits non-retryable terminal error (not_logged_in).
            mode = "terminal"
            second = client.post(
                _TIMELINE_REFRESH_ROUTE, json={**ask, "retry": True}, headers=_JSON
            )
            assert second.status_code == 202
            client.portal.call(_drain)

            after_terminal = client.get(_TIMELINE_ROUTE, params=ask).json()
            assert after_terminal["state"] == "partial"
            assert after_terminal["events"] == [{"kind": "comment", "id": "7"}]
            assert after_terminal["last_refresh"]["outcome"] == "not_logged_in"
            assert "retryable" not in after_terminal

            # Automatic retry is not due after a terminal non-retryable error.
            auto = client.post(_TIMELINE_REFRESH_ROUTE, json=ask, headers=_JSON)
            assert auto.status_code == 200
            assert auto.json()["refresh"] == "not_due"
