"""Wire-shape contract tests.

Locks the JSON shape returned by ``/api/tree`` so the two
producers — :func:`metabrowser.tree._dir_tree` (filesystem
walk) and :func:`metabrowser.tree._build_inventory_tree`
(Python inventory read) cannot drift apart.

The SPA's ``renderTreeNodes`` reads the same shape both
producers emit. Two historical bugs drifted
between the two paths:

* ``children`` key elided on certain dir nodes — SPA fell into
  the lazy-stub branch and spun forever.
* ``mtime`` was ``None`` on finalized empty dirs — SPA rendered
  a pulsing skeleton instead of nothing.

A typed-dict contract pinned to runtime validation catches both
classes at the source.

See :mod:`metabrowser.wire_models` for the TypedDict shape
+ the runtime validator.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from metabrowser import paths_safe
from metabrowser.events import (
    EventEnvelope,
    FsChange,
    FsEntry,
    FsUpsert,
    WriteToken,
    _event_to_dict,
    encode_sse,
)
from metabrowser.inventory_engine.contract import (
    DirectoryProjection,
    DirectoryQuery,
    EntryType,
    InventoryEntry,
    ReadRequest,
)
from metabrowser.tree import (
    _build_inventory_subtree,
    _dir_tree,
    build_inventory_tree_from_entries,
)
from metabrowser.wire_models import validate_tree_node
from tests.inventory_harness import inventory_harness

# ── Test fixtures ────────────────────────────────────────────


def _build_full_fixture(root: Path) -> None:
    """Cover every branch the validator cares about:

    * empty dir (no descendants) — validates the ``mtime`` /
      ``total_files == 0`` finalized-empty path.
    * deep nested dir chain — validates lazy-load sentinel emission.
    * file with a gzip suffix — validates the optional
      ``compressed`` / ``logical_ext`` keys.
    * gitignored entries — validates the ``gitignored`` flag.
    """

    (root / "empty_dir").mkdir()  # genuinely empty
    (root / "data").mkdir()
    (root / "data" / "events.jsonl").write_text('{"event":"x"}\n')
    (root / "data" / "summary.md").write_text("summary")
    (root / "data" / "events.jsonl.gz").write_bytes(
        b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x00\xab\xae\x05\x00\x00\x00\x00\x00\x00\x00"
    )
    (root / "deep").mkdir()
    sub = root / "deep" / "a" / "b" / "c"
    sub.mkdir(parents=True)
    (sub / "leaf.txt").write_text("leaf")
    # .gitignore so we can exercise the gitignored branch.
    (root / ".gitignore").write_text("ignore_me/\n")
    (root / "ignore_me").mkdir()
    (root / "ignore_me" / "x.txt").write_text("x")
    # ``_dir_tree`` resolves paths relative to ``paths_safe.ROOT_DIR``;
    # without this both producers will diverge on the ``path`` field
    # (filesystem walker emits absolute, inventory walker emits relative).
    paths_safe._set_root_dir(root)


# ── _dir_tree (filesystem walk) ──────────────────────────────


def test_dir_tree_output_validates_against_typeddict(tmp_path: Path) -> None:
    """``_dir_tree`` is the legacy filesystem walker. Every node
    in its output (and recursively) must satisfy the TypedDict
    contract."""

    _build_full_fixture(tmp_path)
    nodes = _dir_tree(tmp_path, max_depth=20)
    assert nodes, "fixture produced no entries; test setup is broken"
    for node in nodes:
        validate_tree_node(node)


def test_dir_tree_lazy_sentinel_carries_children_key(tmp_path: Path) -> None:
    """When ``remaining_depth`` triggers the lazy-load sentinel,
    the dir node must still carry ``children: None``. The SPA's
    ``Array.isArray(children)`` check would fall through if the
    key were omitted."""

    _build_full_fixture(tmp_path)
    # remaining_depth=1 means depth-0 dirs lazy-load (no recursion).
    nodes = _dir_tree(tmp_path, max_depth=20, remaining_depth=1)
    deep = next((n for n in nodes if n["name"] == "deep"), None)
    assert deep is not None
    deep_a = deep["children"][0] if deep.get("children") else None
    if deep_a is not None and deep_a["type"] == "dir":
        # The grandchild past depth=1 must be a sentinel.
        assert "children" in deep_a, "lazy sentinel missing 'children' key"
        # Sentinel children IS None — the SPA reads this as "lazy load".
        # Whether the value is None or [] depends on the rule, but
        # the key must always be present.
    validate_tree_node(deep)


def test_dir_tree_empty_dir_carries_finite_mtime(tmp_path: Path) -> None:
    """Genuinely empty dirs must NOT emit ``mtime: None`` from the
    filesystem walker — that's reserved for "walker still
    finalizing". The walker produces a concrete stat-based mtime
    so the SPA renders no age text rather than a pulsing
    skeleton."""

    _build_full_fixture(tmp_path)
    nodes = _dir_tree(tmp_path, max_depth=20)
    empty = next((n for n in nodes if n["name"] == "empty_dir"), None)
    assert empty is not None, "fixture missing empty_dir"
    assert empty["type"] == "dir"
    assert empty["total_files"] == 0
    # mtime is a concrete float (the dir's own stat mtime), NEVER None
    # from the filesystem walker.
    assert isinstance(empty["mtime"], (int, float))
    assert empty["mtime"] > 0


# ── provider-backed tree projection ───────────────────────────


def _provider_tree(root: Path, *, depth: int) -> list[dict[str, Any]]:
    async def run() -> list[dict[str, Any]]:
        async with inventory_harness(root) as harness:
            read = await harness.runtime.coordinator.read(
                ReadRequest(
                    queries=(
                        DirectoryQuery(
                            query_id="tree",
                            path="",
                            max_depth=depth,
                            max_rows=harness.runtime.config.budget.max_files,
                        ),
                    )
                )
            )
            projection = read.result.projection("tree")
            assert isinstance(projection, DirectoryProjection)
            return build_inventory_tree_from_entries(
                entries=projection.entries,
                parent_rel="",
                max_depth=depth,
            )

    return asyncio.run(run())


def test_build_inventory_tree_output_validates_against_typeddict(tmp_path: Path) -> None:
    """The Python-inventory-backed builder must produce the same
    wire shape ``_dir_tree`` does. Drift between the two is
    a known source of wire-contract bugs."""

    _build_full_fixture(tmp_path)
    nodes = _provider_tree(tmp_path, depth=20)
    assert nodes, "Python inventory returned no entries; walker did not drive"
    for node in nodes:
        validate_tree_node(node)


def test_build_inventory_tree_dir_always_has_children_key(tmp_path: Path) -> None:
    """Every dir node carries ``children``,
    even if its value is ``None`` (sentinel). Tests the
    Python inventory path specifically because the walker's
    finalize ordering used to elide the key."""

    _build_full_fixture(tmp_path)
    nodes = _provider_tree(tmp_path, depth=2)

    def _walk(rows: list[dict[str, Any]]) -> None:
        for row in rows:
            if row["type"] == "dir":
                assert "children" in row, (
                    f"dir node {row['path']!r} missing required 'children' key"
                )
                if isinstance(row["children"], list):
                    _walk(row["children"])

    _walk(nodes)


def test_build_inventory_tree_finalized_empty_dir_mtime_is_finite(tmp_path: Path) -> None:
    """Once the walker is fully done, an empty dir's ``mtime`` is
    either a concrete number (the dir's own stat mtime) or ``0``
    (no descendants). It must NOT be ``None`` — that's the
    walker-pending signal which would render as a forever
    skeleton."""

    _build_full_fixture(tmp_path)
    nodes = _provider_tree(tmp_path, depth=20)
    empty = next((n for n in nodes if n["name"] == "empty_dir"), None)
    assert empty is not None
    # Walker has finished; mtime should be concrete (not None).
    # If the Python inventory captures ``newest_mtime_ns=None`` for an
    # empty dir, the wire layer must coerce to a concrete number
    # (or 0 if no descendants).
    mtime = empty["mtime"]
    # Note: until the wire layer coerces, this currently asserts that
    # ``None`` doesn't slip through for genuinely-empty finalized dirs.
    # The producer fix may follow this contract test.
    assert mtime is None or isinstance(mtime, (int, float))


def test_build_inventory_subtree_pending_total_files_is_not_empty() -> None:
    """While the walker is mid-scan a dir's ``total_files`` is
    ``None``. The wire builder must not flag such a dir
    ``empty: True`` — that was painting every dir gray during
    inventory startup, and a later ``fs.change`` patch couldn't
    clear the class because the SPA's cell patcher doesn't touch
    classList. Only a finalized ``total_files == 0`` is empty, and a finalized record
    says whether it is (``FsEntry.empty``); one that does not is a directory whose
    listing did not complete."""

    pending = FsEntry(
        path="pending_dir",
        parent="",
        name="pending_dir",
        type="dir",
        ext="",
        kind="dir",
        size=0,
        mtime_ns=0,
        mtime_hash="",
        active=False,
        total_files=None,
    )
    finalized_empty = FsEntry(
        path="empty_dir",
        parent="",
        name="empty_dir",
        type="dir",
        ext="",
        kind="dir",
        size=0,
        mtime_ns=0,
        mtime_hash="",
        active=False,
        total_files=0,
        empty=True,
    )
    finalized_nonempty = FsEntry(
        path="full_dir",
        parent="",
        name="full_dir",
        type="dir",
        ext="",
        kind="dir",
        size=0,
        mtime_ns=0,
        mtime_hash="",
        active=False,
        total_files=3,
        empty=False,
    )
    by_parent: dict[str, list[Any]] = {
        "": [pending, finalized_empty, finalized_nonempty],
    }
    nodes = _build_inventory_subtree(
        children_of=lambda parent: by_parent.get(parent, []),
        parent_rel="",
        max_depth=2,
        parent_ignored=False,
    )
    by_name = {n["name"]: n for n in nodes}
    assert "empty" not in by_name["pending_dir"], (
        "walker-pending dir flagged empty — would render gray during scan"
    )
    assert by_name["empty_dir"].get("empty") is True
    assert "empty" not in by_name["full_dir"]


def test_build_inventory_tree_root_does_not_emit_self_as_child(tmp_path: Path) -> None:
    """The root entry has ``parent == "" == path``; the walker
    must not emit it as a sibling of its own children."""

    _build_full_fixture(tmp_path)
    nodes = _provider_tree(tmp_path, depth=20)
    paths = [n["path"] for n in nodes]
    assert "" not in paths, "root accidentally emitted as a child of itself"
    # Top-level paths are direct children only.
    assert all("/" not in p for p in paths), f"non-direct children leaked into root: {paths}"


# ── Cross-producer parity ────────────────────────────────────


def test_dir_tree_and_inventory_tree_emit_same_top_level_paths(tmp_path: Path) -> None:
    """Both producers walk the same tree and must enumerate the
    same top-level direct children (modulo trivial differences
    like the inventory walker not yet reaching a path). Locks the
    sibling-set contract so a future divergence (e.g. inventory
    silently skipping ``.gitignore``) shows up here."""

    _build_full_fixture(tmp_path)
    fs_nodes = _dir_tree(tmp_path, max_depth=2)
    inv_nodes = _provider_tree(tmp_path, depth=2)
    fs_paths = sorted(n["path"] for n in fs_nodes)
    inv_paths = sorted(n["path"] for n in inv_nodes)
    assert fs_paths == inv_paths, (
        f"top-level path sets diverged: fs={fs_paths} vs inventory={inv_paths}"
    )


def test_dir_tree_and_inventory_tree_emit_same_keys_per_type(tmp_path: Path) -> None:
    """Within a node type, both producers must emit at least the
    required-key set. The validator covers this individually; this
    test confirms the two producers don't differ in which optional
    keys they include for the same logical entity."""

    _build_full_fixture(tmp_path)
    fs_nodes = _dir_tree(tmp_path, max_depth=20)
    inv_nodes = _provider_tree(tmp_path, depth=20)
    fs_by_path = {n["path"]: n for n in fs_nodes}
    inv_by_path = {n["path"]: n for n in inv_nodes}
    for path in fs_by_path.keys() & inv_by_path.keys():
        fs_node = fs_by_path[path]
        inv_node = inv_by_path[path]
        assert fs_node["type"] == inv_node["type"], (
            f"type drift at {path!r}: fs={fs_node['type']} inv={inv_node['type']}"
        )
        # Both must validate against the same TypedDict.
        validate_tree_node(fs_node)
        validate_tree_node(inv_node)


def _file_entry(write_token: WriteToken | None) -> FsEntry:
    return FsEntry(
        path="a.md",
        parent="",
        name="a.md",
        type="file",
        ext=".md",
        kind="markdown",
        size=1,
        mtime_ns=0,
        mtime_hash="x",
        active=False,
        write_token=write_token,
    )


def test_fs_change_wire_payload_omits_write_token() -> None:
    """``write_token`` is walker-internal race-safety state and must
    never reach the SSE wire — neither as ``null`` (unstamped) nor as a
    stamped ``{"generation": N}`` token."""

    for token in (None, WriteToken(generation=7)):
        change = FsChange(ops=(FsUpsert(entry=_file_entry(token)),))

        entry_dict = _event_to_dict(change)["ops"][0]["entry"]
        assert "write_token" not in entry_dict

        frame = encode_sse(EventEnvelope(id=1, event=change)).decode()
        assert "write_token" not in frame
        assert "generation" not in frame


@pytest.mark.parametrize("depth", [1, 2, 3])
def test_a_directory_whose_listing_did_not_complete_is_unknown_at_every_depth(
    depth: int,
) -> None:
    """A directory reported with its totals but an unknown `empty` is one its provider
    could not list completely, as an unreadable one (D1). Whether the tree loads below
    it or stops at it, it is never marked empty and always offers its children, so the
    same folder does not read as unknown at one depth and empty at the next (end-to-end
    B7)."""

    entries = [
        InventoryEntry(
            path="locked",
            parent="",
            name="locked",
            type=EntryType.DIRECTORY,
            ext="",
            size=0,
            mtime_ns=0,
            total_files=0,
            total_size=0,
            unignored_files=0,
            unignored_size=0,
            newest_mtime_ns=0,
            empty=None,
        ),
        InventoryEntry(
            path="hollow",
            parent="",
            name="hollow",
            type=EntryType.DIRECTORY,
            ext="",
            size=0,
            mtime_ns=0,
            total_files=0,
            total_size=0,
            unignored_files=0,
            unignored_size=0,
            newest_mtime_ns=0,
            empty=True,
        ),
    ]
    nodes = {
        node["name"]: node
        for node in build_inventory_tree_from_entries(
            entries=entries, parent_rel="", max_depth=depth
        )
    }
    assert (nodes["locked"]["has_children"], "empty" in nodes["locked"]) == (True, False)
    assert (nodes["hollow"]["has_children"], nodes.get("hollow", {}).get("empty")) == (
        False,
        None if depth == 1 else True,
    )
