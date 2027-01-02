"""Tests for server-side caching, ETag/304 validators, and local delivery behavior.

Covers:
1. ``/api/kpress/render`` parent-side LRU cache, trust isolation, ``raw_versions``
   revalidation, ETag/304, and off-loop ``logical_size`` on POST ``source_override``.
2. ``/api/file`` pre-304 short-circuit avoiding gzip/zlib decompression scans.
3. Local-folder ``ComparisonCache`` keyed by config/attributes fingerprint,
   invalidated on attribute/config edits, and ``delivery.gzip_wanted`` parity.
4. ``github/pull-rendered-diff`` validators (``private, no-cache`` vs ``immutable``)
   and Git-pin content routes (``/api/file``, ``/raw``, ``/api/kpress/render``,
   ``/api/rollup``) including ``409 pin_changed`` precedence over ``304``.
5. Structured plugin ``/parsed`` 304 and ``?projection=nodes`` parse LRU cache + 304.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import os
import threading
import zlib
from pathlib import Path
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from metabrowser import delivery, gz_io, http_caching, kpress_adapter, server
from metabrowser.builtin_plugins.diff import sidekick as diff_sidekick
from metabrowser.builtin_plugins.diff.comparison_cache import ComparisonCache
from metabrowser.builtin_plugins.structured import nodes_route
from metabrowser.capabilities import DEFAULT_CAPABILITIES, Capabilities, set_capabilities
from metabrowser.diff.adapters.git import GitDiffSource
from metabrowser.git.tree_source import GitPath
from metabrowser.plugin_loader.static_assets import build_plugin_routes
from metabrowser.source_routes import PIN_HEADER
from tests.diff_fixture_repo import build_diff_fixture, git
from tests.git_pin_harness import fast_import_store, pinned_client
from tests.required_tools import needs_git

_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _wire(name: bytes) -> str:
    return GitPath.from_segments(*name.split(b"/")).to_wire()


# ── 1. /api/kpress/render parent-side LRU cache & ETag/304 ──────────────


def test_kpress_render_parent_cache_etag_304_and_raw_versions_invalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pic.png").write_bytes(_PNG + b"v1")
    doc = tmp_path / "doc.md"
    doc.write_text("# Hello\n\n![pic](pic.png)\n", encoding="utf-8")
    server._set_root_dir(tmp_path)
    server._KPRESS_RENDER_CACHE.clear()

    renders = 0
    real_render = kpress_adapter.render_kpress_view

    def counted_render(**kwargs: Any) -> dict[str, Any]:
        nonlocal renders
        renders += 1
        return real_render(**kwargs)

    monkeypatch.setattr(kpress_adapter, "render_kpress_view", counted_render)
    with TestClient(server.app) as client:
        first = client.get("/api/kpress/render", params={"path": "doc.md", "view": "rendered"})
        assert first.status_code == 200
        assert renders == 1
        assert first.headers["cache-control"] == "no-cache"
        etag = first.headers["etag"]
        assert etag
        v1 = first.json()["raw_versions"]["pic.png"]

        # Repeat GET hits parent cache without calling KPress again.
        repeat = client.get("/api/kpress/render", params={"path": "doc.md", "view": "rendered"})
        assert repeat.status_code == 200
        assert repeat.content == first.content
        assert repeat.headers["etag"] == etag
        assert renders == 1

        # Conditional GET returns 304 Not Modified without calling KPress.
        not_modified = client.get(
            "/api/kpress/render",
            params={"path": "doc.md", "view": "rendered"},
            headers={"if-none-match": etag},
        )
        assert not_modified.status_code == 304
        assert not_modified.content == b""
        assert not_modified.headers["etag"] == etag
        assert not_modified.headers["cache-control"] == "no-cache"
        assert renders == 1

        # Replacing an embedded image updates raw_versions AND moves the ETag,
        # without re-running KPress on the unchanged Markdown source.
        (tmp_path / "pic.png").write_bytes(_PNG + b"v2-longer")
        img_changed = client.get(
            "/api/kpress/render",
            params={"path": "doc.md", "view": "rendered"},
            headers={"if-none-match": etag},
        )
        assert img_changed.status_code == 200
        assert img_changed.json()["raw_versions"]["pic.png"] != v1
        assert img_changed.headers["etag"] != etag
        assert renders == 1

        # Editing the Markdown file misses the cache and produces a new ETag.
        doc.write_text("# Updated\n\n![pic](pic.png)\n", encoding="utf-8")
        stamp = doc.stat().st_mtime_ns + 5_000_000_000
        os.utime(doc, ns=(stamp, stamp))
        edited = client.get(
            "/api/kpress/render",
            params={"path": "doc.md", "view": "rendered"},
            headers={"if-none-match": img_changed.headers["etag"]},
        )
        assert edited.status_code == 200
        assert "Updated" in edited.json()["html"]
        assert edited.headers["etag"] != img_changed.headers["etag"]
        assert renders == 2


def test_kpress_render_cache_and_etag_strictly_separate_trust_modes(
    tmp_path: Path,
) -> None:
    (tmp_path / "doc.md").write_text("# Trust Test\n\n<p class='custom'>body</p>\n")
    server._set_root_dir(tmp_path)
    server._KPRESS_RENDER_CACHE.clear()
    with TestClient(server.app) as client:
        trusted = client.get("/api/kpress/render", params={"path": "doc.md", "view": "document"})
        assert trusted.status_code == 200
        assert trusted.json().get("inert") is not True
        trusted_etag = trusted.headers["etag"]

        set_capabilities(Capabilities(active_content=False, mutations=False))
        try:
            # Sending the trusted ETag under untrusted mode MUST NOT 304 or reuse trusted HTML.
            inert = client.get(
                "/api/kpress/render",
                params={"path": "doc.md", "view": "document"},
                headers={"if-none-match": trusted_etag},
            )
            assert inert.status_code == 200
            assert inert.json().get("inert") is True
            inert_etag = inert.headers["etag"]
            assert inert_etag != trusted_etag

            # Untrusted conditional GET with inert ETag returns 304.
            inert_304 = client.get(
                "/api/kpress/render",
                params={"path": "doc.md", "view": "document"},
                headers={"if-none-match": inert_etag},
            )
            assert inert_304.status_code == 304
        finally:
            set_capabilities(DEFAULT_CAPABILITIES)

        # Back in trusted mode, sending the inert ETag MUST NOT 304.
        back = client.get(
            "/api/kpress/render",
            params={"path": "doc.md", "view": "document"},
            headers={"if-none-match": inert_etag},
        )
        assert back.status_code == 200
        assert back.json().get("inert") is not True
        assert back.headers["etag"] == trusted_etag


def test_kpress_render_post_caches_by_source_override_and_sizes_gzip_off_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "doc.md.gz"
    src.write_bytes(gzip.compress(b"# Compressed\n"))
    server._set_root_dir(tmp_path)
    server._KPRESS_RENDER_CACHE.clear()

    read_threads: list[int] = []
    real_read_text = server._read_artifact_text

    def tracked_read_text(*args: Any, **kwargs: Any) -> Any:
        read_threads.append(threading.get_ident())
        return real_read_text(*args, **kwargs)

    renders = 0
    real_render = kpress_adapter.render_kpress_view

    def counted_render(**kwargs: Any) -> dict[str, Any]:
        nonlocal renders
        renders += 1
        return real_render(**kwargs)

    monkeypatch.setattr(server, "_read_artifact_text", tracked_read_text)
    monkeypatch.setattr(kpress_adapter, "render_kpress_view", counted_render)

    async def run() -> int:
        loop_thread = threading.get_ident()
        body = {
            "path": "doc.md.gz",
            "view": "rendered",
            "profile": "document",
            "source_text": "# Override A\n",
        }
        with TestClient(server.app) as client:
            r1 = client.post("/api/kpress/render", json=body)
            r2 = client.post("/api/kpress/render", json=body)
            r3 = client.post(
                "/api/kpress/render",
                json={**body, "source_text": "# Override B\n"},
            )
            assert r1.status_code == 200 and r2.status_code == 200 and r3.status_code == 200
            assert r1.content == r2.content
            assert "Override B" in r3.json()["html"]
            assert renders == 2
            # POST with explicit source_override does not re-read the compressed source body on disk.
            assert read_threads == []
        return loop_thread

    # Also verify directly on the active asyncio loop that GET compressed reads run off-loop.
    async def check_off_loop() -> None:
        server._KPRESS_RENDER_CACHE.clear()
        read_threads.clear()
        loop_thread = threading.get_ident()

        class _FakeGetRequest:
            def __init__(self) -> None:
                self.method = "GET"
                self.query_params: dict[str, str] = {
                    "path": "doc.md.gz",
                    "view": "rendered",
                    "profile": "document",
                }
                self.headers: dict[str, str] = {}

        resp = await server.api_kpress_render(_FakeGetRequest())  # type: ignore[arg-type]
        assert resp.status_code == 200
        assert read_threads and all(tid != loop_thread for tid in read_threads)

    asyncio.run(run())
    asyncio.run(check_off_loop())


# ── 2. _api_file_impl pre-304 gzip/zlib scan skip ───────────────────────


def test_api_file_304_skips_gzip_decompression_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "notes.txt.gz"
    target.write_bytes(gzip.compress(b"line one\nline two\n" * 100))
    server._set_root_dir(tmp_path)

    with TestClient(server.app) as client:
        first = client.get("/api/file", params={"path": "notes.txt.gz"})
        assert first.status_code == 200
        etag = first.headers["etag"]
        assert first.json()["size_uncompressed"] == len(b"line one\nline two\n" * 100)

        # Simulate server restart / LRU eviction of the compressed-size cache.
        gz_io._uncompressed_size_cached.cache_clear()
        opens = 0
        real_open = gz_io.ArtifactPath.open_binary

        def counted_open(self: gz_io.ArtifactPath, *args: Any, **kwargs: Any) -> Any:
            nonlocal opens
            opens += 1
            return real_open(self, *args, **kwargs)

        monkeypatch.setattr(gz_io.ArtifactPath, "open_binary", counted_open)

        hit = client.get(
            "/api/file",
            params={"path": "notes.txt.gz"},
            headers={"if-none-match": etag},
        )
        assert hit.status_code == 304
        assert hit.content == b""
        assert hit.headers["etag"] == etag
        assert opens == 0, "304 on an unchanged .gz file must not decompress it"

        # Editing the file misses 304 and returns the fresh body with a new ETag.
        target.write_bytes(gzip.compress(b"replaced content\n"))
        stamp = target.stat().st_mtime_ns + 5_000_000_000
        os.utime(target, ns=(stamp, stamp))
        changed = client.get(
            "/api/file",
            params={"path": "notes.txt.gz"},
            headers={"if-none-match": etag},
        )
        assert changed.status_code == 200
        assert changed.json()["content"] == "replaced content\n"
        assert changed.headers["etag"] != etag
        assert opens > 0


def test_api_file_wildcard_if_none_match_does_not_mask_corrupt_zlib(tmp_path: Path) -> None:
    corrupt = tmp_path / "broken.txt.zlib"
    corrupt.write_bytes(zlib.compress(b"hello")[:-2])
    server._set_root_dir(tmp_path)
    with TestClient(server.app) as client:
        resp = client.get(
            "/api/file",
            params={"path": "broken.txt.zlib"},
            headers={"if-none-match": "*"},
        )
        assert resp.status_code == 200
        assert resp.json()["type"] == "error"


# ── 3. Local-folder comparison cache & delivery.gzip_wanted ─────────────


@needs_git
def test_local_folder_comparison_cache_shares_manifest_and_honors_local_delivery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    base, target = build_diff_fixture(root)
    server._set_root_dir(root)
    monkeypatch.setattr(diff_sidekick, "_COMPARISONS", ComparisonCache())

    manifest_calls = 0
    real_manifest = GitDiffSource.manifest

    async def counted_manifest(source: GitDiffSource, resolved: Any) -> Any:
        nonlocal manifest_calls
        manifest_calls += 1
        return await real_manifest(source, resolved)

    monkeypatch.setattr(GitDiffSource, "manifest", counted_manifest)

    delivery.serve_locally(True)
    try:
        local_client = TestClient(server.app, client=("127.0.0.1", 51000))
        remote_client = TestClient(server.app, client=("192.168.1.50", 51000))
        gzip_hdr = {"accept-encoding": "gzip"}

        params = {
            "left": base,
            "right": target,
            "base_policy": "merge_base",
            "build": http_caching.BUILD_TAG,
        }
        # Local loopback client gets uncompressed bytes (even with Accept-Encoding: gzip).
        first = local_client.get("/api/plugin/diff/comparison", params=params, headers=gzip_hdr)
        assert first.status_code == 200
        assert "content-encoding" not in first.headers
        assert first.headers["cache-control"] == "private, no-cache"
        assert "immutable" not in first.headers["cache-control"]
        assert manifest_calls == 1

        # Cached repeat for loopback client ALSO stays uncompressed and runs no Git.
        repeat_local = local_client.get(
            "/api/plugin/diff/comparison", params=params, headers=gzip_hdr
        )
        assert repeat_local.status_code == 200
        assert "content-encoding" not in repeat_local.headers
        assert repeat_local.content == first.content
        assert manifest_calls == 1

        # Non-loopback client hits the same cache and DOES receive gzip.
        repeat_remote = remote_client.get(
            "/api/plugin/diff/comparison", params=params, headers=gzip_hdr
        )
        assert repeat_remote.status_code == 200
        assert repeat_remote.headers["content-encoding"] == "gzip"
        assert repeat_remote.content == first.content
        assert manifest_calls == 1

        # Deferred file & view=types share the cached manifest (0 new manifest calls).
        one_file = local_client.get(
            "/api/plugin/diff/comparison", params={**params, "file": "a.py"}
        )
        types_view = local_client.get(
            "/api/plugin/diff/comparison", params={**params, "view": "types"}
        )
        assert one_file.status_code == 200 and types_view.status_code == 200
        assert manifest_calls == 1

        # Editing .git/info/attributes invalidates the folder token and ETag.
        info_attrs = root / ".git" / "info" / "attributes"
        info_attrs.parent.mkdir(parents=True, exist_ok=True)
        info_attrs.write_text("a.py -diff\n")
        after = local_client.get(
            "/api/plugin/diff/comparison",
            params=params,
            headers={"if-none-match": first.headers["etag"]},
        )
        assert after.status_code == 200
        assert after.headers["etag"] != first.headers["etag"]
        assert manifest_calls == 2

        # Symbolic refs on a local folder stay uncached.
        symbolic = local_client.get(
            "/api/plugin/diff/comparison", params={"revision": "HEAD"}, headers=gzip_hdr
        )
        assert symbolic.status_code == 200
        assert "etag" not in symbolic.headers
    finally:
        delivery.serve_locally(False)


# ── 4. Git-pin content routes validators ────────────────────────────────
# (pull-rendered-diff validator tests live in tests/test_github_pull_snapshot.py
# so they run in the Makefile's ADMITTED_GIT_TESTS suite.)


@needs_git
def test_git_pin_content_routes_etag_304_and_pin_changed_precedence(tmp_path: Path) -> None:
    store, commit_a = fast_import_store(
        tmp_path / "a",
        {
            b"README.md": b"# Pin A\n\nBody text.\n",
            b"data.json": b'{"version": 1}\n',
            b"sub/note.txt": b"hello a\n",
        },
    )
    # Create a second commit in the same store with modified files.
    work = tmp_path / "work"
    git(tmp_path, "clone", "-q", str(store), str(work))
    (work / "README.md").write_text("# Pin B\n\nUpdated body.\n")
    (work / "sub" / "note.txt").write_text("hello b\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "second")
    commit_b = git(work, "rev-parse", "HEAD").decode().strip()
    git(store, "fetch", "-q", str(work), f"{commit_b}:refs/heads/second")

    readme_wire = _wire(b"README.md")
    note_wire = _wire(b"sub/note.txt")
    sub_wire = _wire(b"sub")

    async def run() -> None:
        etags_a: dict[str, str] = {}
        async with pinned_client(store, commit_a) as (client, _subject):
            routes = {
                "file": ("/api/file", {"path": readme_wire}),
                "folder": ("/api/file", {"path": sub_wire}),
                "raw": ("/raw", {"path": note_wire}),
                "kpress": ("/api/kpress/render", {"path": readme_wire, "view": "document"}),
                "rollup": ("/api/rollup", {"path": ""}),
            }
            for name, (url, params) in routes.items():
                first = await client.get(url, params=params)
                assert first.status_code == 200, (name, first.text)
                assert first.headers["cache-control"] == "private, no-cache", name
                etag = first.headers["etag"]
                assert etag, name
                etags_a[name] = etag

                # Conditional GET on the same pin returns 304.
                hit = await client.get(
                    url,
                    params=params,
                    headers={"if-none-match": etag, PIN_HEADER: commit_a},
                )
                assert hit.status_code == 304 and hit.content == b"", name
                assert hit.headers["etag"] == etag, name

                # CRITICAL: Stale X-Metabrowser-Pin on /api/* returns 409 pin_changed
                # BEFORE any 304 check!
                if url.startswith("/api/"):
                    stale = await client.get(
                        url,
                        params=params,
                        headers={"if-none-match": etag, PIN_HEADER: commit_b},
                    )
                    assert stale.status_code == 409, (name, stale.status_code)
                    assert stale.json()["code"] == "pin_changed", name

        # Switch to commit_b: sending commit_a's ETags MUST return 200 with new content & ETags.
        async with pinned_client(store, commit_b) as (client, _subject):
            for name, (url, params) in (
                ("file", ("/api/file", {"path": readme_wire})),
                ("folder", ("/api/file", {"path": sub_wire})),
                ("raw", ("/raw", {"path": note_wire})),
                ("kpress", ("/api/kpress/render", {"path": readme_wire, "view": "document"})),
                ("rollup", ("/api/rollup", {"path": ""})),
            ):
                switched = await client.get(
                    url,
                    params=params,
                    headers={"if-none-match": etags_a[name]},
                )
                assert switched.status_code == 200, name
                assert switched.headers["etag"] != etags_a[name], name

    asyncio.run(run())


# ── 5. Structured plugin /parsed 304 & ?projection=nodes parse LRU cache ─


def test_structured_parsed_304_skips_parse_and_invalidates_on_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import metabrowser.builtin_plugins.structured as structured_mod

    target = tmp_path / "config.json"
    target.write_text('{"a": 1, "b": 2}\n', encoding="utf-8")
    server._set_root_dir(tmp_path)
    plugins = [p for p in server._LOADED_PLUGINS if p.name == "structured"]

    loads = 0
    real_load = structured_mod.load_structured_payload

    async def counted_load(*args: Any, **kwargs: Any) -> Any:
        nonlocal loads
        loads += 1
        return await real_load(*args, **kwargs)

    monkeypatch.setattr(structured_mod, "load_structured_payload", counted_load)

    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        first = client.get("/api/plugin/structured/parsed", params={"path": "config.json"})
        assert first.status_code == 200
        assert loads == 1
        etag = first.headers["etag"]
        assert first.headers["cache-control"] == "no-cache"

        hit = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "config.json"},
            headers={"if-none-match": etag},
        )
        assert hit.status_code == 304 and hit.content == b""
        assert hit.headers["etag"] == etag
        assert loads == 1, "304 on /parsed must not invoke load_structured_payload"

        target.write_text('{"a": 99, "b": 2}\n', encoding="utf-8")
        stamp = target.stat().st_mtime_ns + 5_000_000_000
        os.utime(target, ns=(stamp, stamp))
        changed = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "config.json"},
            headers={"if-none-match": etag},
        )
        assert changed.status_code == 200
        assert changed.json()["parsed"]["a"] == 99
        assert changed.headers["etag"] != etag
        assert loads == 2


@pytest.mark.parametrize(
    ("name", "content", "extra_params", "paths"),
    [
        (
            "big.json",
            json.dumps({"alpha": {"x": 1, "y": 2}, "beta": [10, 20, 30]}).encode(),
            {},
            ("[]", '["alpha"]', '["beta"]', '["alpha","x"]'),
        ),
        (
            "big.yaml",
            b"alpha:\n  x: 1\n  y: 2\nbeta:\n  - 10\n  - 20\n",
            {},
            ("[]", '["alpha"]', '["beta"]', '["alpha","y"]'),
        ),
        (
            "doc.md",
            b"---\nalpha:\n  x: 1\nbeta:\n  - 10\n---\n# Body\n",
            {"frontmatter": "1"},
            ("[]", '["alpha"]', '["beta"]'),
        ),
        (
            "fenced.md",
            b"# Doc\n\n```yaml\nalpha:\n  x: 1\nbeta:\n  - 10\n```\n",
            {"fence_line": "3"},
            ("[]", '["alpha"]', '["beta"]'),
        ),
    ],
)
def test_structured_nodes_parse_cache_avoids_reread_and_reparse_and_supports_304(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    content: bytes,
    extra_params: dict[str, str],
    paths: tuple[str, ...],
) -> None:
    target = tmp_path / name
    target.write_bytes(content)
    server._set_root_dir(tmp_path)
    nodes_route._NODES_PARSE_CACHE.clear()

    reads = 0
    parses = 0
    post_resolves = 0
    real_read = nodes_route.read_content_window  # pyright: ignore[reportPrivateImportUsage]
    real_parse = nodes_route.parse_structured
    real_resolve = nodes_route.resolve_content  # pyright: ignore[reportPrivateImportUsage]

    async def counted_read(*args: Any, **kwargs: Any) -> Any:
        nonlocal reads
        reads += 1
        return await real_read(*args, **kwargs)

    def counted_parse(*args: Any, **kwargs: Any) -> Any:
        nonlocal parses
        parses += 1
        return real_parse(*args, **kwargs)

    async def counted_resolve(*args: Any, **kwargs: Any) -> Any:
        nonlocal post_resolves
        post_resolves += 1
        return await real_resolve(*args, **kwargs)

    monkeypatch.setattr(nodes_route, "read_content_window", counted_read)
    monkeypatch.setattr(nodes_route, "parse_structured", counted_parse)
    monkeypatch.setattr(nodes_route, "resolve_content", counted_resolve)

    plugins = [p for p in server._LOADED_PLUGINS if p.name == "structured"]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        etags: list[str] = []
        for node_path in paths:
            resp = client.get(
                "/api/plugin/structured/parsed",
                params={"path": name, "projection": "nodes", "node": node_path, **extra_params},
            )
            assert resp.status_code == 200, resp.text
            assert resp.json()["status"] == "ready"
            assert resp.headers["cache-control"] == "no-cache"
            etags.append(resp.headers["etag"])

        assert reads == 1, "expanding nodes must not re-read the file from disk"
        assert parses == 1, "expanding nodes must not re-parse the document"
        assert post_resolves == 1, "post-read resolve must not run on cache hits"
        assert len(set(etags)) == len(paths), "distinct node paths must carry distinct ETags"

        # 304 short-circuit on repeated selection does zero reads and zero parses.
        hit = client.get(
            "/api/plugin/structured/parsed",
            params={"path": name, "projection": "nodes", "node": paths[0], **extra_params},
            headers={"if-none-match": etags[0]},
        )
        assert hit.status_code == 304 and hit.content == b""
        assert reads == 1 and parses == 1

        # Stale mtime_hash still returns 409 even with matching If-None-Match.
        stale = client.get(
            "/api/plugin/structured/parsed",
            params={
                "path": name,
                "projection": "nodes",
                "node": paths[0],
                "mtime_hash": "stale-hash",
                **extra_params,
            },
            headers={"if-none-match": etags[0]},
        )
        assert stale.status_code == 409
        assert stale.json()["status"] == "changed"

        # Modifying the file invalidates the parse cache and moves the ETag.
        updated = content.replace(b"10", b"99")
        target.write_bytes(updated)
        stamp = target.stat().st_mtime_ns + 5_000_000_000
        os.utime(target, ns=(stamp, stamp))
        fresh = client.get(
            "/api/plugin/structured/parsed",
            params={"path": name, "projection": "nodes", "node": '["beta"]', **extra_params},
            headers={"if-none-match": etags[2]},
        )
        assert fresh.status_code == 200
        assert fresh.json()["children"][0]["node"]["value"] == "99"
        assert fresh.headers["etag"] != etags[2]
        assert reads == 2 and parses == 2


def test_structured_parse_cache_and_etags_isolate_roots_and_clear_on_root_switch(
    tmp_path: Path,
) -> None:
    """Two roots with identical path, byte size, and mtime must not collide in cache or ETag."""
    root_a = tmp_path / "root-a"
    root_b = tmp_path / "root-b"
    root_a.mkdir()
    root_b.mkdir()
    data_a = b'{"secret": "aaaa"}\n'
    data_b = b'{"secret": "bbbb"}\n'
    assert len(data_a) == len(data_b)
    file_a = root_a / "config.json"
    file_b = root_b / "config.json"
    file_a.write_bytes(data_a)
    file_b.write_bytes(data_b)
    fixed_ns = 1_700_000_000_000_000_000
    os.utime(file_a, ns=(fixed_ns, fixed_ns))
    os.utime(file_b, ns=(fixed_ns, fixed_ns))

    plugins = [p for p in server._LOADED_PLUGINS if p.name == "structured"]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        server._set_root_dir(root_a)
        nodes_a = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "config.json", "projection": "nodes", "node": "[]"},
        )
        assert nodes_a.status_code == 200
        assert nodes_a.json()["children"][0]["node"]["value"] == "aaaa"
        assert len(nodes_route._NODES_PARSE_CACHE._items) == 1
        etag_nodes_a = nodes_a.headers["etag"]

        parsed_a = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "config.json"},
        )
        assert parsed_a.status_code == 200
        etag_parsed_a = parsed_a.headers["etag"]

        # Switching roots clears _NODES_PARSE_CACHE via register_root_callback and moves ETags.
        server._set_root_dir(root_b)
        assert len(nodes_route._NODES_PARSE_CACHE._items) == 0

        nodes_b = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "config.json", "projection": "nodes", "node": "[]"},
            headers={"if-none-match": etag_nodes_a},
        )
        assert nodes_b.status_code == 200
        assert nodes_b.json()["children"][0]["node"]["value"] == "bbbb"
        assert nodes_b.headers["etag"] != etag_nodes_a

        parsed_b = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "config.json"},
            headers={"if-none-match": etag_parsed_a},
        )
        assert parsed_b.status_code == 200
        assert parsed_b.headers["etag"] != etag_parsed_a


def test_structured_parsed_handler_304_requires_held_lease(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """parsed_handler must check ref.lease.require_held() before answering 304."""
    from metabrowser.builtin_plugins import structured as structured_plugin
    from metabrowser.source import ContentRef, SourceLease

    target = tmp_path / "data.json"
    target.write_text('{"k": 1}\n', encoding="utf-8")
    server._set_root_dir(tmp_path)

    lease = SourceLease(generation=1)
    real_resolve = structured_plugin.resolve_content

    async def leased_resolve(raw_path: str) -> ContentRef | None:
        ref = await real_resolve(raw_path)
        if ref is None:
            return None
        return ContentRef(
            identity=ref.identity,
            logical_ext=ref.logical_ext,
            fingerprint=ref.fingerprint,
            stored_size=ref.stored_size,
            reader=ref.reader,
            lease=lease,
            storage_tag=ref.storage_tag,
        )

    monkeypatch.setattr(structured_plugin, "resolve_content", leased_resolve)
    plugins = [p for p in server._LOADED_PLUGINS if p.name == "structured"]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        first = client.get("/api/plugin/structured/parsed", params={"path": "data.json"})
        assert first.status_code == 200
        etag = first.headers["etag"]

        lease.release()
        stale = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "data.json"},
            headers={"if-none-match": etag},
        )
        assert stale.status_code == 409


def test_structured_nodes_compact_offsets_and_keep_source_subsumption(tmp_path: Path) -> None:
    """ASCII documents omit offsets; non-ASCII use array('I'); keep_source=True evicts False."""
    from array import array

    from metabrowser.structured_nodes import parse_structured

    ascii_parsed = parse_structured(b'{"a": 1, "b": "hello"}', "json")
    assert ascii_parsed.offsets is None
    assert ascii_parsed.retained_bytes >= ascii_parsed.node_count * 320

    utf8_parsed = parse_structured('{"a": "café"}'.encode(), "json")
    assert isinstance(utf8_parsed.offsets, array)
    assert utf8_parsed.offsets.typecode == "I"

    yaml_file = tmp_path / "doc.yaml"
    yaml_file.write_text("alpha:\n  x: 1\nbeta:\n  y: 2\n", encoding="utf-8")
    server._set_root_dir(tmp_path)
    nodes_route._NODES_PARSE_CACHE.clear()

    plugins = [p for p in server._LOADED_PLUGINS if p.name == "structured"]
    with TestClient(Starlette(routes=build_plugin_routes(plugins))) as client:
        r1 = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "doc.yaml", "projection": "nodes", "node": "[]"},
        )
        assert r1.status_code == 200
        assert len(nodes_route._NODES_PARSE_CACHE._items) == 1

        # copy=row inserts keep_source=True and must evict the subsumed keep_source=False entry.
        r2 = client.get(
            "/api/plugin/structured/parsed",
            params={"path": "doc.yaml", "projection": "nodes", "node": '["alpha"]', "copy": "row"},
        )
        assert r2.status_code == 200
        assert "copy_text" in r2.json()
        assert len(nodes_route._NODES_PARSE_CACHE._items) == 1
        sole_entry = next(iter(nodes_route._NODES_PARSE_CACHE._items.values()))
        assert isinstance(sole_entry, nodes_route._CachedStandalone)
        assert sole_entry.parsed is not None
        assert sole_entry.parsed.keep_source is True


def test_kpress_render_cache_root_clear_post_isolation_and_oversized_eviction(
    tmp_path: Path,
) -> None:
    """B4/C4/A8: root switch clears cache, POST overrides cannot evict GET entries, and oversized updates evict stale keys."""
    from metabrowser.server import (
        _KPRESS_POST_RENDER_CACHE,
        _KPRESS_RENDER_CACHE,
        _cached_kpress_render_entry,
        _KpressRenderCache,
    )

    # 1. Weight accounting: empty embedded_paths drops base_payload (1x); non-empty keeps it (2x).
    body = b'{"html":"<p>hi</p>"}'
    no_embed = _cached_kpress_render_entry(
        base_payload={"html": "<p>hi</p>"},
        embedded_paths=(),
        logical_size=10,
        raw_versions={},
        body_bytes=body,
    )
    assert no_embed.base_payload is None
    assert no_embed.weight == len(body)

    with_embed = _cached_kpress_render_entry(
        base_payload={"html": "<p>hi</p>"},
        embedded_paths=("pic.png",),
        logical_size=10,
        raw_versions={"pic.png": "v1"},
        body_bytes=body,
    )
    assert with_embed.base_payload is not None
    assert with_embed.weight == len(body) * 2

    # 2. Oversized replacement evicts the stale key instead of leaving it pinned.
    small_cache = _KpressRenderCache(max_entries=4, max_bytes=100, max_entry_bytes=50)
    small_cache.put(("k",), no_embed)
    assert small_cache.get(("k",)) is no_embed
    oversized = _cached_kpress_render_entry(
        base_payload={"html": "x" * 60},
        embedded_paths=(),
        logical_size=60,
        raw_versions={},
        body_bytes=b"x" * 60,
    )
    small_cache.put(("k",), oversized)
    assert small_cache.get(("k",)) is None
    assert small_cache._bytes == 0

    # 3. GET and POST caches are partitioned and both clear on root switch.
    doc = tmp_path / "readme.md"
    doc.write_text("# Hello\n", encoding="utf-8")
    server._set_root_dir(tmp_path)
    _KPRESS_RENDER_CACHE.clear()
    _KPRESS_POST_RENDER_CACHE.clear()

    with TestClient(server.app) as client:
        r_get = client.get("/api/kpress/render", params={"path": "readme.md"})
        assert r_get.status_code == 200
        assert len(_KPRESS_RENDER_CACHE._items) == 1
        assert len(_KPRESS_POST_RENDER_CACHE._items) == 0

        r_post = client.post(
            "/api/kpress/render",
            json={"path": "readme.md", "view": "document", "source_text": "# Override\n"},
        )
        assert r_post.status_code == 200
        assert len(_KPRESS_RENDER_CACHE._items) == 1
        assert len(_KPRESS_POST_RENDER_CACHE._items) == 1

    other = tmp_path / "other"
    other.mkdir()
    server._set_root_dir(other)
    assert len(_KPRESS_RENDER_CACHE._items) == 0
    assert len(_KPRESS_POST_RENDER_CACHE._items) == 0
