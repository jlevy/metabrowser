"""The four built-in data hooks answer the same for a folder and a pin of it.

Each hook is served the same fixture twice: once from an attached filesystem
root, once from an immutable Git-revision pin of a tree with the same bytes.
Whatever a hook reports about the content itself has to match. What legitimately
differs is the address space -- an inventory path against a ``GitPath`` wire --
and the fingerprint, an mtime hash against a blob object id. ``/api/file`` and
KPress choose a file's kind for those hooks, so a name's kind has to match too.

This is the regression guard for the content-reader port: a hook that reached
past it for a host path, or branched on the subject kind, would answer one of
these two and not the other.
"""

from __future__ import annotations

import asyncio
import base64
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from cachetools import LRUCache
from httpx2 import ASGITransport, AsyncClient

import metabrowser.builtin_plugins.binary.sidekick as binary_sidekick
import metabrowser.builtin_plugins.diff.sidekick as diff_sidekick
import metabrowser.builtin_plugins.structured as structured_sidekick
import metabrowser.builtin_plugins.structured.parser as structured_parser
from metabrowser import kpress_adapter, paths_safe, server
from metabrowser.diff.adapters.patch_file import MAX_PATCH_BYTES
from metabrowser.diff.markdown_projection_worker import InertRender, ProjectionWorker
from metabrowser.git.tree_source import GitPath
from metabrowser.paths_safe import _set_root_dir
from metabrowser.server import app
from metabrowser.source import (
    AttachedFilesystemSubject,
    attach_subject,
    read_content_window,
    reset_source_session,
)
from tests.git_pin_harness import fast_import_store, overwrite_tree, pinned_client

LOG = (
    b'{"type":"system","subtype":"init","model":"claude-opus-4-20250514"}\n'
    b'{"type":"assistant","message":{"role":"assistant",'
    b'"content":[{"type":"text","text":"hello"}]}}\n'
)
CONFIG = b'{"name": "pin", "count": 2, "tags": ["a", "b"]}\n'
PATCH = (
    b"diff --git a/src/app.py b/src/app.py\n"
    b"--- a/src/app.py\n"
    b"+++ b/src/app.py\n"
    b"@@ -1,1 +1,1 @@\n"
    b"-old\n"
    b"+new\n"
    b"diff --git a/gone.txt b/gone.txt\n"
    b"deleted file mode 100644\n"
    b"--- a/gone.txt\n"
    b"+++ /dev/null\n"
    b"@@ -1,1 +0,0 @@\n"
    b"-bye\n"
)
BYTES = bytes(range(256)) * 4
# A name's last extension chooses its kind, on a folder and on a pin, whatever comes before
# it. Each row states the answer as well, because two sources that both read a file as
# plain text would agree too. The type filter's compound tail is another matter: it keeps
# ``.min.js`` whole, on both sources.
COMPOUND_NAMES: dict[bytes, tuple[bytes, str, str]] = {
    b"run.codex.jsonl": (LOG, "jsonl", "agent-log"),
    b"Upper.Case.JSONL": (LOG, "jsonl", "agent-log"),
    b"plan.runbook.md": (b"---\ntitle: Plan\n---\n# Plan\n", "text", "markdown"),
    b"conf.prod.json": (CONFIG, "text", "structured"),
    b"conf.prod.yaml": (b"a: 1\n", "text", "structured"),
    b"fix.v2.patch": (PATCH, "text", "diff"),
    b"thumb.small.png": (b"\x89PNG\r\n\x1a\n" + bytes(32), "image", "image"),
    b"logo.dark.svg": (b"<svg/>", "image", "image"),
    b"bundle.min.js": (b"var x;\n", "text", "text"),
}
# A segment of Metabrowser's own event log: the file's name is what makes it one.
EVENT_LOG_NAME = b"events-20261119T220000Z-p7007-000.jsonl"
EVENT_LOG = (
    Path(__file__).parent / "fixtures" / "event-log-views" / EVENT_LOG_NAME.decode()
).read_bytes()
FILES: dict[bytes, bytes] = {
    b"session.jsonl": LOG,
    EVENT_LOG_NAME: EVENT_LOG,
    b"config.json": CONFIG,
    b"change.patch": PATCH,
    b"refused.rej": PATCH,
    b"nul.bin": BYTES,
    **{name: body for name, (body, _type, _kind) in COMPOUND_NAMES.items()},
}

# Identity and fingerprint are the two fields that must differ between an
# inventory path and a pinned blob; everything else describes the content.
ADDRESS_FIELDS = frozenset({"path", "mtime_hash"})


@asynccontextmanager
async def _folder_client(tmp_path: Path) -> AsyncGenerator[AsyncClient, None]:
    root = tmp_path / "folder"
    root.mkdir()
    for name, body in FILES.items():
        (root / name.decode()).write_bytes(body)
    original = paths_safe.ROOT_DIR
    _set_root_dir(root)
    attach_subject(AttachedFilesystemSubject(root))
    try:
        async with app.router.lifespan_context(app):
            transport = ASGITransport(app=app, raise_app_exceptions=True)
            async with AsyncClient(transport=transport, base_url="http://testserver") as client:
                yield client
    finally:
        # A phase boundary, not teardown: the pin half of each test runs after this,
        # and must not find the folder still served. The folder's files are then
        # overwritten, so a pin read answered from them cannot agree by accident.
        reset_source_session()
        _set_root_dir(original)
        overwrite_tree(root)


def _wire(native: str) -> str:
    return GitPath.from_display(native).to_wire()


def _content_fields(payload: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in payload.items() if key not in ADDRESS_FIELDS}


def _both(tmp_path: Path, route: str, native: str, **params: Any) -> tuple[Any, Any]:
    """Call one hook against a folder and against a pin of the same tree."""

    async def _run() -> tuple[Any, Any]:
        async with _folder_client(tmp_path) as client:
            folder = await client.get(route, params={"path": native, **params})
        store, commit = fast_import_store(tmp_path / "git", FILES)
        async with pinned_client(store, commit) as (client, _subject):
            pinned = await client.get(route, params={"path": _wire(native), **params})
        assert folder.status_code == 200, folder.text
        assert pinned.status_code == 200, pinned.text
        assert str(store) not in pinned.text
        return folder.json(), pinned.json()

    (tmp_path / "git").mkdir(parents=True, exist_ok=True)
    return asyncio.run(_run())


def test_binary_chunk_reports_the_same_window(tmp_path: Path) -> None:
    folder, pinned = _both(
        tmp_path, "/api/plugin/binary/chunk", "nul.bin", offset="300", limit="64"
    )
    assert base64.b64decode(folder["content_base64"]) == BYTES[300:364]
    assert _content_fields(folder) == _content_fields(pinned)
    assert folder["logical_size"] == len(BYTES)
    assert folder["path"] == "nul.bin"
    assert pinned["path"] == _wire("nul.bin")
    assert folder["mtime_hash"] != pinned["mtime_hash"]


def test_structured_parsed_reports_the_same_tree(tmp_path: Path) -> None:
    folder, pinned = _both(tmp_path, "/api/plugin/structured/parsed", "config.json")
    assert folder["parsed"] == {"name": "pin", "count": 2, "tags": ["a", "b"]}
    assert _content_fields(folder) == _content_fields(pinned)
    assert folder["size"] == len(CONFIG)


def test_structured_parsed_reports_the_stored_size_past_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Past the parse cap both sources say ``truncated``, and ``size`` is the whole file's.

    Under a folder that is the size on disk; on a pin it is the blob's length. Neither
    is the number of bytes the bounded read returned.
    """

    cap = len(CONFIG) // 2
    monkeypatch.setattr(structured_sidekick, "STRUCTURED_PARSE_MAX_BYTES", cap)
    # A pin's payload is cached by blob id, and another test parses this blob whole.
    # This test's cache is its own, so neither reads what the other stored.
    monkeypatch.setattr(structured_parser, "_PAYLOAD_CACHE", LRUCache(maxsize=4))
    folder, pinned = _both(tmp_path, "/api/plugin/structured/parsed", "config.json")
    assert _content_fields(folder) == _content_fields(pinned)
    assert (folder["truncated"], folder["parsed"]) == (True, None)
    assert folder["size"] == pinned["size"] == len(CONFIG) > cap


def test_a_byte_bound_below_zero_answers_the_same_on_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A setting below zero is settled in the hook, so a pin answers as a folder does.

    The content reader refuses a negative bound on both source kinds; neither hook
    passes one to it.
    """

    monkeypatch.setattr(binary_sidekick, "BINARY_PREVIEW_CHUNK_BYTES", -1)
    folder, pinned = _both(tmp_path / "chunk", "/api/plugin/binary/chunk", "nul.bin", offset="300")
    assert _content_fields(folder) == _content_fields(pinned)
    assert (folder["type"], folder["bytes_read"], folder["has_more"]) == ("binary_chunk", 0, True)

    monkeypatch.setattr(structured_sidekick, "STRUCTURED_PARSE_MAX_BYTES", -1)
    monkeypatch.setattr(structured_parser, "_PAYLOAD_CACHE", LRUCache(maxsize=4))
    folder, pinned = _both(tmp_path / "cap", "/api/plugin/structured/parsed", "config.json")
    assert _content_fields(folder) == _content_fields(pinned)
    assert (folder["type"], folder["truncated"], folder["parsed"]) == ("structured", True, None)


def test_agent_log_charts_report_the_same_tallies(tmp_path: Path) -> None:
    folder, pinned = _both(tmp_path, "/api/plugin/agents/charts", "session.jsonl")
    assert folder["summary"]["metadata"]["adapter"] == "claude"
    # The charts payload carries no address fields at all, so it matches whole.
    assert folder == pinned


@pytest.mark.parametrize("route", ["timeline", "slowest", "kinds", "errors"])
def test_event_log_views_report_the_same_story(tmp_path: Path, route: str) -> None:
    folder, pinned = _both(tmp_path, f"/api/plugin/event-log/{route}", EVENT_LOG_NAME.decode())
    # No answer names an address, so each is the same whole.
    assert folder == pinned
    assert folder["log"]["records"] == 58
    assert folder["log"]["unfinished"] == 2


def test_diff_document_reports_the_same_change_set(tmp_path: Path) -> None:
    folder, pinned = _both(tmp_path, "/api/plugin/diff/document", "change.patch")
    assert [change["kind"] for change in folder["manifest"]["files"]] == ["modified", "deleted"]
    assert folder == pinned


def test_diff_children_list_the_same_rows(tmp_path: Path) -> None:
    folder, pinned = _both(tmp_path, "/api/plugin/diff/children", "change.patch")
    rows = [(row["name"], row["badge"]) for row in folder["children"]]
    assert rows == [("src/app.py", "M"), ("gone.txt", "D")]
    assert rows == [(row["name"], row["badge"]) for row in pinned["children"]]
    # Child addresses stay in each source's own space, rooted at the request.
    assert folder["children"][0]["path"].startswith("change.patch/")
    assert pinned["children"][0]["path"].startswith(f"{_wire('change.patch')}/")


def test_diff_document_narrows_to_one_inner_path_on_both(tmp_path: Path) -> None:
    async def _run() -> tuple[Any, Any]:
        async with _folder_client(tmp_path) as client:
            folder = await client.get(
                "/api/plugin/diff/document", params={"path": "change.patch/src/app.py"}
            )
        store, commit = fast_import_store(tmp_path / "git", FILES)
        async with pinned_client(store, commit) as (client, _subject):
            pinned = await client.get(
                "/api/plugin/diff/document",
                params={"path": f"{_wire('change.patch')}/src/app.py"},
            )
        return folder, pinned

    (tmp_path / "git").mkdir(parents=True, exist_ok=True)
    folder, pinned = asyncio.run(_run())
    assert folder.status_code == 200, folder.text
    assert pinned.status_code == 200, pinned.text
    assert [change["kind"] for change in folder.json()["manifest"]["files"]] == ["modified"]
    assert folder.json() == pinned.json()


def test_a_hook_refuses_the_other_kind_of_identity(tmp_path: Path) -> None:
    """A GitPath wire under a folder, and an inventory path under a pin, are 404."""

    async def _run() -> list[int]:
        statuses: list[int] = []
        async with _folder_client(tmp_path) as client:
            statuses.append(
                (
                    await client.get(
                        "/api/plugin/structured/parsed", params={"path": _wire("config.json")}
                    )
                ).status_code
            )
        store, commit = fast_import_store(tmp_path / "git", FILES)
        async with pinned_client(store, commit) as (client, _subject):
            statuses.append(
                (
                    await client.get(
                        "/api/plugin/structured/parsed", params={"path": "config.json"}
                    )
                ).status_code
            )
        return statuses

    (tmp_path / "git").mkdir(parents=True, exist_ok=True)
    assert asyncio.run(_run()) == [404, 404]


def _diff_responses(tmp_path: Path, route: str, native: str, inner: str = "") -> tuple[Any, Any]:
    """One diff hook's response for *native*, or a virtual child of it, on both sources."""

    suffix = f"/{inner}" if inner else ""

    async def _run() -> tuple[Any, Any]:
        async with _folder_client(tmp_path) as client:
            folder = await client.get(route, params={"path": f"{native}{suffix}"})
        store, commit = fast_import_store(tmp_path / "git", FILES)
        async with pinned_client(store, commit) as (client, _subject):
            pinned = await client.get(route, params={"path": f"{_wire(native)}{suffix}"})
        assert str(store) not in pinned.text
        return folder, pinned

    (tmp_path / "git").mkdir(parents=True, exist_ok=True)
    return asyncio.run(_run())


def test_a_patch_past_the_cap_is_never_read_past_it_on_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bound is on the read, so a multi-GB file never lands in memory.

    This has to watch the read. ``_parse_bytes`` also slices to the cap, so a hook that
    read a whole file would answer exactly what it answers now.
    """

    bound = MAX_PATCH_BYTES + 1
    monkeypatch.setitem(FILES, b"past-the-cap.patch", b"x" * (bound + 1024))
    asked: list[int] = []

    async def spy(ref: Any, *, offset: int = 0, max_bytes: int) -> Any:
        asked.append(max_bytes)
        return await read_content_window(ref, offset=offset, max_bytes=max_bytes)

    monkeypatch.setattr(diff_sidekick, "read_content_window", spy)

    folder, pinned = _diff_responses(tmp_path, "/api/plugin/diff/document", "past-the-cap.patch")

    assert (folder.status_code, pinned.status_code) == (200, 200)
    assert asked == [bound, bound]


@pytest.mark.parametrize(
    ("native", "kinds"),
    [("refused.rej", ["modified", "deleted"]), ("config.json", [])],
    ids=["a-diff-under-another-name", "a-file-holding-no-diff"],
)
def test_diff_document_parses_a_file_whatever_it_is_called_on_both(
    tmp_path: Path, native: str, kinds: list[str]
) -> None:
    """The document hook reads the file it is given; its name is the kind system's business.

    A plugin may add match rules to the ``diff`` kind, so ``/api/file`` can send the
    Diff view to a file that is not named ``.patch`` or ``.diff``, and the view's data
    request must not then answer 404. 0.11.0 parsed any file under a folder, and a pin
    answers as the folder does: the read is bounded the same way on both, and a pin
    serves every blob this hook can reach through ``/api/file`` already.
    """

    folder, pinned = _diff_responses(tmp_path, "/api/plugin/diff/document", native)
    assert (folder.status_code, pinned.status_code) == (200, 200), (folder.text, pinned.text)
    assert [change["kind"] for change in folder.json()["manifest"]["files"]] == kinds
    assert bool(folder.json()["resolved"]["warnings"]) is (not kinds)
    assert folder.json() == pinned.json()


def test_diff_container_stays_scoped_to_patch_names_on_both(tmp_path: Path) -> None:
    """Child rows and virtual children exist only inside ``.patch`` and ``.diff`` files."""

    children = _diff_responses(tmp_path / "rows", "/api/plugin/diff/children", "refused.rej")
    assert [response.status_code for response in children] == [404, 404]
    assert [response.json()["error"] for response in children] == ["diff_children"] * 2

    inner = _diff_responses(
        tmp_path / "inner", "/api/plugin/diff/document", "refused.rej", "src/app.py"
    )
    assert [response.status_code for response in inner] == [404, 404]
    assert [response.json()["error"] for response in inner] == ["diff_document"] * 2


def _view_ids(payload: Mapping[str, Any]) -> list[str]:
    return [view["id"] for view in payload["views"]]


@pytest.mark.parametrize(("path", "kind"), [("thumb.small.png", "image"), ("nul.bin", "binary")])
def test_a_live_file_only_view_requires_a_direct_filesystem_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str, kind: str
) -> None:
    views = server._PLUGIN_VIEWS_BY_KIND.get(kind, [])
    monkeypatch.setitem(
        server._PLUGIN_VIEWS_BY_KIND,
        kind,
        [
            *views,
            {
                "id": "local",
                "label": "Local",
                "key": "l",
                "local_file": True,
                "local_file_exts": {Path(path).suffix},
                "accepts_metadata": True,
            },
        ],
    )

    folder, pinned = _both(tmp_path, "/api/file", path)
    assert "local" in _view_ids(folder)
    assert "local" not in _view_ids(pinned)
    assert [
        view["id"]
        for view in server._views_for_kind(kind, local_ext=Path(path).suffix, metadata_only=True)
    ] == ["local"]
    assert server._views_for_kind(kind, local_ext=".txt", metadata_only=True) == []

    async def check_aliases() -> None:
        root = tmp_path / "alias-scope"
        root.mkdir()
        async with _folder_client(root) as client:
            link = root / "folder" / path.replace(".", ".link.", 1)
            link.symlink_to(path)
            try:
                for alias in (link.name, f"./{path}"):
                    response = await client.get("/api/file", params={"path": alias})
                    assert response.status_code == 200
                    assert response.json()["kind"] == kind
                    assert "local" not in _view_ids(response.json())
            finally:
                link.unlink()

    asyncio.run(check_aliases())


def test_a_compound_name_opens_as_the_same_kind_on_both(tmp_path: Path) -> None:
    """``/api/file`` chooses a kind from the name's last extension on either source."""

    async def _run() -> tuple[dict[bytes, Any], dict[bytes, Any]]:
        async with _folder_client(tmp_path) as client:
            folder = {
                name: (await client.get("/api/file", params={"path": name.decode()})).json()
                for name in COMPOUND_NAMES
            }
        store, commit = fast_import_store(tmp_path / "git", FILES)
        async with pinned_client(store, commit) as (client, _subject):
            pinned = {
                name: (await client.get("/api/file", params={"path": _wire(name.decode())})).json()
                for name in COMPOUND_NAMES
            }
        return folder, pinned

    (tmp_path / "git").mkdir(parents=True, exist_ok=True)
    folder, pinned = asyncio.run(_run())
    for name, (_body, expected_type, expected_kind) in COMPOUND_NAMES.items():
        assert (folder[name]["type"], folder[name]["kind"]) == (expected_type, expected_kind), name
        assert (pinned[name]["type"], pinned[name]["kind"]) == (expected_type, expected_kind), name
        expected_live_views = ["tail"] if expected_kind == "agent-log" else []
        assert _view_ids(folder[name]) == _view_ids(pinned[name]) + expected_live_views, name
        assert "tail" not in _view_ids(pinned[name]), name
        assert folder[name].get("summary") == pinned[name].get("summary"), name
        assert folder[name].get("frontmatter") == pinned[name].get("frontmatter"), name
        # A folder's JSONL and image envelopes carry no ``ext``; a pin's always does.
        assert pinned[name]["ext"] == folder[name].get("ext", pinned[name]["ext"]), name
    assert pinned[b"bundle.min.js"]["ext"] == ".js"
    assert pinned[b"run.codex.jsonl"]["ext"] == ".jsonl"
    assert pinned[b"plan.runbook.md"]["frontmatter"] == {"title": "Plan"}


def test_a_patch_under_a_compound_name_is_a_container_on_both(tmp_path: Path) -> None:
    folder, pinned = _diff_responses(tmp_path, "/api/file", "fix.v2.patch", "src/app.py")
    assert (folder.status_code, pinned.status_code) == (200, 200), (folder.text, pinned.text)
    assert folder.json()["kind"] == pinned.json()["kind"] == "diff"
    assert folder.json()["ext"] == pinned.json()["ext"] == ".patch"
    assert pinned.json()["container_inner"] == "src/app.py"


def test_kpress_renders_a_compound_markdown_name_as_markdown_on_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both renders are asked for the same kind, extension, and front matter.

    A trusted folder renders in the server (``kpress_adapter.render_kpress_view``). A pin
    always runs under the untrusted profile (``capabilities.capabilities_for``), so its
    document renders in the Markdown child, which gets an ``InertRender``.
    """

    seen: list[tuple[str, str, Any]] = []
    original = kpress_adapter.render_kpress_view

    def _capture(**kwargs: Any) -> Any:
        seen.append((kwargs["kind"], kwargs["ext"], kwargs["frontmatter"]))
        return original(**kwargs)

    inert = ProjectionWorker.render_inert

    async def _capture_inert(worker: ProjectionWorker, request: InertRender) -> dict[str, Any]:
        seen.append((request.kind, request.ext, request.frontmatter))
        return await inert(worker, request)

    monkeypatch.setattr(kpress_adapter, "render_kpress_view", _capture)
    monkeypatch.setattr(ProjectionWorker, "render_inert", _capture_inert)
    _both(tmp_path, "/api/kpress/render", "plan.runbook.md", view="rendered")
    assert seen == [("markdown", ".md", {"title": "Plan"})] * 2
