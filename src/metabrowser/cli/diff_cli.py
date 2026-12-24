"""``metab --diff``: File Diff Format from the command line.

The CLI is the standalone test surface for the diff data plane: the same
documents the browser renders, produced with no server running and
captured by the tryscript goldens. ``SPEC`` is ``BASE..TARGET``, a
single revision (compared against its first parent), or a path to a
``.patch``/``.diff`` file. ``--format json`` emits the hydrated
ChangeSetDocument; the text form is a fixed-width summary.
``--diff-check`` runs the apply oracle and reports the tree hashes it
compared.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import NoReturn

import typer

from metabrowser.diff.adapters.base import DiffSourceError
from metabrowser.diff.adapters.git import (
    GitDiffSource,
    PatchHydration,
    display_path,
    mark_past_the_bounds,
    say_left_out,
)
from metabrowser.diff.adapters.patch_file import MAX_PATCH_BYTES, name_paths, parse_unified_patch
from metabrowser.diff.apply import ApplyError, TreeEntry, TreeSnapshot, apply_change_set
from metabrowser.diff.format import (
    Availability,
    ChangeKind,
    ChangeSetDocument,
    ContentRefKind,
    EntryType,
    FileChange,
    SnapshotKind,
    dump_document,
    validate_document,
)
from metabrowser.errors import CLIError
from metabrowser.git.process import GitError, run_git

_KIND_LETTERS = {
    ChangeKind.added: "A",
    ChangeKind.deleted: "D",
    ChangeKind.modified: "M",
    ChangeKind.renamed: "R",
    ChangeKind.copied: "C",
    ChangeKind.type_changed: "T",
    ChangeKind.unmerged: "U",
}


def _fail(message: str, *, raise_cli_error: bool = False) -> NoReturn:
    if raise_cli_error:
        raise CLIError(message)
    typer.echo(f"diff error: {message}", err=True)
    raise typer.Exit(code=2)


def _load_patch_document(
    root: Path, spec: str, *, raise_cli_error: bool = False
) -> ChangeSetDocument:
    candidate = (root / spec).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        _fail(f"patch path {spec!r} escapes the served root", raise_cli_error=raise_cli_error)
    data = candidate.read_bytes()[: MAX_PATCH_BYTES + 1]
    return parse_unified_patch(data)


async def _hydrate_git_document(root: Path, spec: str) -> ChangeSetDocument:
    source = GitDiffSource(root)
    if "..." in spec:
        # Git's three-dot idiom: compare right against the merge base —
        # the semantics a pull-request diff uses.
        left, _, right = spec.partition("...")
        intent: dict[str, str] = {"left": left, "right": right, "base_policy": "merge_base"}
    elif ".." in spec:
        left, _, right = spec.partition("..")
        intent = {"left": left, "right": right}
    else:
        intent = {"revision": spec}
    resolved = await source.resolve(intent)
    manifest = await source.manifest(resolved)
    ready_ids = [
        change.id for change in manifest.files if change.availability is Availability.ready
    ]
    # One diff run and one parse for the files within the bound (review R3), and one run
    # a file for the rest, which the page asks for as the reader reaches them: the
    # document is the page's once every file has been reached, and a file too large alone
    # is said to be, as the page says it.
    hydration = (
        await source.hydrate_each(resolved, ready_ids, manifest=manifest)
        if ready_ids
        else PatchHydration({})
    )
    files = list(manifest.files)
    if hydration.left_out:
        files, resolved = say_left_out(files, resolved, hydration.left_out)
    files = mark_past_the_bounds(files, hydration)
    document = ChangeSetDocument(
        schema="file-diff-v1",
        schema_version=1,
        resolved=resolved,
        manifest=manifest.model_copy(update={"files": tuple(files)}),
        patches=hydration.patches,
    )
    return validate_document(dump_document(document))


def _build_document(root: Path, spec: str, *, raise_cli_error: bool = False) -> ChangeSetDocument:
    if spec.endswith((".patch", ".diff")) and (root / spec).is_file():
        return _load_patch_document(root, spec, raise_cli_error=raise_cli_error)
    try:
        return asyncio.run(_hydrate_git_document(root, spec))
    except (DiffSourceError, GitError) as exc:
        _fail(str(exc), raise_cli_error=raise_cli_error)


def line_totals(additions: int | None, deletions: int | None) -> str:
    """A change's lines as every lines summary says them, in the text form's ASCII signs.

    The browser's rule, ``changeLine`` in ``static/formatters.js`` (docs/design-system.md,
    "Brief Change Line"; mb-efum, mb-ox6a), at the one place the CLI writes line totals: a
    total of zero is left out, "+12" or "-3", a count not known is "?", and a change of no
    lines reads "0 lines". ``tests/test_cli_line_totals.py`` holds it to the browser's cases.
    """
    shown = [
        f"{sign}{'?' if count is None else count}"
        for sign, count in (("+", additions), ("-", deletions))
        if count != 0
    ]
    return " ".join(shown) or "0 lines"


def _describe(change: FileChange) -> str:
    letter = _KIND_LETTERS[change.kind]
    if change.similarity is not None:
        letter = f"{letter}{change.similarity}"
    old, new = change.old, change.new
    if change.kind in (ChangeKind.renamed, ChangeKind.copied) and old and new:
        name = f"{old.path} -> {new.path}"
    else:
        side = new or old
        assert side is not None
        name = side.path
    notes: list[str] = []
    if old and new and old.mode is not new.mode:
        notes.append(f"{old.mode.value}->{new.mode.value}")
    if old and new and old.entry_type is not new.entry_type:
        notes.append(f"{old.entry_type.value}->{new.entry_type.value}")
    if change.availability is not Availability.ready:
        notes.append(change.availability.value)
    elif change.additions is not None and change.deletions is not None:
        notes.append(line_totals(change.additions, change.deletions))
    return f"{letter:<4} {name}" + (f"  [{', '.join(notes)}]" if notes else "")


def _print_text(document: ChangeSetDocument) -> None:
    resolved = document.resolved
    left = resolved.left.id or resolved.left.kind.value
    right = resolved.right.id or resolved.right.kind.value
    typer.echo(f"comparison {resolved.comparison_id} ({resolved.base_policy.value})")
    typer.echo(f"left  {left}")
    typer.echo(f"right {right}")
    totals = document.manifest.totals
    exactness = "exact" if totals.exact else "estimated"
    typer.echo(
        f"files {totals.files}  {line_totals(totals.additions, totals.deletions)}  ({exactness})"
    )
    # What the source could not model is said above the files, as the page says it.
    for warning in resolved.warnings:
        typer.echo(f"warning: {warning}")
    for change in document.manifest.files:
        typer.echo(_describe(change))
    if document.manifest.truncated:
        typer.echo(f"truncated: continue from cursor {document.manifest.cursor!r}")


def _print_patch(
    document: ChangeSetDocument, wanted_path: str, *, raise_cli_error: bool = False
) -> None:
    for change in document.manifest.files:
        side = change.new or change.old
        if side is None or side.path != wanted_path:
            continue
        patch = document.patches.get(change.id)
        if patch is None:
            _fail(
                f"{wanted_path!r} carries no textual patch ({change.availability.value})",
                raise_cli_error=raise_cli_error,
            )
            return
        for hunk in patch.hunks:
            heading = f" {hunk.heading}" if hunk.heading else ""
            typer.echo(
                f"@@ -{hunk.old_start},{hunk.old_count} +{hunk.new_start},{hunk.new_count} @@"
                + heading
            )
            for line in hunk.lines:
                marker = {"context": " ", "add": "+", "del": "-"}[line.op.value]
                typer.echo(f"{marker}{line.text}")
                if line.no_newline:
                    typer.echo("\\ No newline at end of file")
        return
    _fail(
        f"no changed file named {wanted_path!r} in this comparison",
        raise_cli_error=raise_cli_error,
    )


async def _materialize(root: Path, revision: str) -> TreeSnapshot:
    # Here rather than at the top: only --diff-check needs the store reader's module.
    from metabrowser.git.tree_source import iter_ls_tree_records

    listing = await run_git(["ls-tree", "-r", "-z", "--full-tree", revision], cwd=root)
    entries: dict[str, TreeEntry] = {}
    for mode_raw, obj_type, oid, path_raw in iter_ls_tree_records(listing):
        path = path_raw.decode("utf-8", "surrogateescape")
        if obj_type == "commit":
            entries[path] = TreeEntry(EntryType.submodule, mode_raw, oid.encode("ascii"))
            continue
        content = await run_git(["cat-file", "blob", oid], cwd=root)
        entry_type = EntryType.symlink if mode_raw == "120000" else EntryType.file
        entries[path] = TreeEntry(entry_type, mode_raw, content)
    return TreeSnapshot(entries=entries)


def _check_apply(
    root: Path,
    document: ChangeSetDocument,
    *,
    raise_cli_error: bool = False,
    check_flag: str = "--diff-check",
) -> None:
    """The oracle, from the command line: rebuild the target tree and compare."""
    resolved = document.resolved
    if resolved.right.kind is not SnapshotKind.commit or resolved.right.id is None:
        _fail(
            f"{check_flag} needs a revision comparison, not a patch file",
            raise_cli_error=raise_cli_error,
        )
        return
    # The oracle applies every file, so a comparison with a file it cannot apply is refused
    # by name: a file too large for one patch, one the diff did not produce, or one unmerged.
    unapplied = [
        change
        for change in document.manifest.files
        if change.availability not in (Availability.ready, Availability.binary)
    ]
    if unapplied:
        states = sorted({change.availability.value for change in unapplied})
        _fail(
            f"{check_flag} cannot apply {len(unapplied)} file(s) that are "
            f"{', '.join(states)}: {name_paths([display_path(change) for change in unapplied])}",
            raise_cli_error=raise_cli_error,
        )
        return

    async def run_check() -> tuple[str, str]:
        base_tree = (
            await _materialize(root, str(resolved.left.id))
            if resolved.left.id is not None
            else TreeSnapshot()
        )
        target_tree = await _materialize(root, str(resolved.right.id))
        # apply's resolver is synchronous, so every referenced side is
        # prefetched here and served from memory.
        prefetched: dict[tuple[str, str], bytes] = {}
        for change in document.manifest.files:
            for side_name, entry in (("old", change.old), ("new", change.new)):
                if entry is not None and entry.content.kind is ContentRefKind.git_object:
                    prefetched[(change.id, side_name)] = await run_git(
                        ["cat-file", "blob", str(entry.content.oid)], cwd=root
                    )

        def resolve_content(change: FileChange, side: str) -> bytes:
            try:
                return prefetched[(change.id, side)]
            except KeyError as exc:
                raise DiffSourceError(f"no content for {change.id}/{side}") from exc

        produced = apply_change_set(document, base_tree, resolve_content)
        return produced.tree_hash(), target_tree.tree_hash()

    try:
        produced_hash, target_hash = asyncio.run(run_check())
    except ApplyError as exc:
        # A document the oracle cannot apply at all is a refusal, not a traceback.
        _fail(
            f"{check_flag} could not apply this comparison: {exc}",
            raise_cli_error=raise_cli_error,
        )
        return
    typer.echo(f"produced {produced_hash}")
    typer.echo(f"target   {target_hash}")
    if produced_hash != target_hash:
        typer.echo("apply: MISMATCH", err=True)
        raise typer.Exit(code=1)
    typer.echo("apply: clean")


def run_diff(
    root: Path,
    *,
    spec: str,
    fmt: str,
    patch_path: str | None,
    check: bool,
    raise_cli_error: bool = False,
    check_flag: str = "--diff-check",
) -> None:
    if fmt == "yaml":
        # Silence would claim success while printing the wrong format.
        _fail(
            "--format yaml is not supported in diff mode; use text or json",
            raise_cli_error=raise_cli_error,
        )
    document = _build_document(root, spec, raise_cli_error=raise_cli_error)
    if check:
        _check_apply(root, document, raise_cli_error=raise_cli_error, check_flag=check_flag)
        return
    if patch_path is not None:
        _print_patch(document, patch_path, raise_cli_error=raise_cli_error)
        return
    if fmt == "json":
        json.dump(dump_document(document), sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return
    _print_text(document)
