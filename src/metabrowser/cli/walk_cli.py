"""Walk mode: run the inventory walker and dump the result, no server.

Selected with ``metab ROOT --walk``. Runs the *same* walker and tree
builder the server uses, with no HTTP server and no browser. The web UI
only renders what these produce, so this is the full walk, analyze, and
build pipeline under test. Argument parsing lives in
:mod:`metabrowser.cli.main`.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer

from metabrowser.cli.common import apply_log_level, cli_logging, validate_contained_path
from metabrowser.dotenv import load_dotenv_chain as _load_dotenv_chain
from metabrowser.errors import CLIError
from metabrowser.inventory_engine.contract import (
    InventoryContractError,
    QueryWorkLimitError,
    parse_inventory_path,
)
from metabrowser.inventory_engine.selection import InventoryProvider, provider_selection
from metabrowser.inventory_moved import inventory_outcome
from metabrowser.settings import RECENT_WINDOW_SECONDS
from metabrowser.tree_filter import TreeFilter, parse_recency, parse_types
from metabrowser.walk import (
    DETAIL_LEVELS,
    FORMATS,
    dump_tree,
    filtered_walk_report,
    stream_dump_lines,
    walk_report,
)

# Bounded windows only: "all" is the absence of the option.
RECENCY_WINDOW_CHOICES: tuple[str, ...] = tuple(
    key for key, seconds in RECENT_WINDOW_SECONDS.items() if seconds
)

# Suffixes for --min-size. A unit parser, not a second catalog of buckets:
# the size buckets the nav menu offers are the browser's labels, and what
# crosses any boundary here is a byte count.
_SIZE_SUFFIXES: dict[str, int] = {"k": 1024, "m": 1024**2, "g": 1024**3}


def validate_format(value: str) -> str:
    """Click callback: reject a ``--format`` outside the walker's formats."""
    if value not in FORMATS:
        raise typer.BadParameter(f"must be one of {', '.join(FORMATS)}")
    return value


def validate_detail(value: str) -> str:
    """Click callback: reject a ``--detail`` outside the report levels."""
    if value not in DETAIL_LEVELS:
        raise typer.BadParameter(f"must be one of {', '.join(DETAIL_LEVELS)}")
    return value


def validate_age(value: str) -> str:
    """Click callback: reject an ``--age`` outside the shared recency windows."""
    if value and value not in RECENCY_WINDOW_CHOICES:
        raise typer.BadParameter(f"must be one of {', '.join(RECENCY_WINDOW_CHOICES)}")
    return value


def parse_min_size(value: str) -> int:
    """Read a ``--min-size`` value as bytes, accepting a k/m/g suffix."""

    text = value.strip().lower()
    if not text:
        return 0
    multiplier = _SIZE_SUFFIXES.get(text[-1])
    if multiplier is not None:
        text = text[:-1]
    number = float(text)
    if number < 0:
        raise ValueError("must not be negative")
    return int(number * (multiplier or 1))


def validate_min_size(value: str) -> str:
    """Click callback: reject a ``--min-size`` that is not a byte count."""
    try:
        parse_min_size(value)
    except ValueError as exc:
        raise typer.BadParameter(
            f"{value!r} is not a size; use bytes or a k/m/g suffix (10m)"
        ) from exc
    return value


def run_walk(
    root: Path,
    *,
    fmt: str = "text",
    stream: bool = False,
    subpath: str = "",
    detail: str = "all",
    max_depth: int,
    max_files: int,
    log_level: str = "",
    types: tuple[str, ...] = (),
    age: str = "",
    min_size: str = "",
    include_ignored: bool = True,
) -> None:
    """Walk ``root`` with the inventory walker and dump the result."""
    _load_dotenv_chain()
    apply_log_level(log_level)
    tree_filter = TreeFilter(
        recency_seconds=parse_recency(age),
        types=parse_types(types),
        min_size=parse_min_size(min_size),
        include_ignored=include_ignored,
    )
    with cli_logging():
        try:
            _run_walk(root, fmt, stream, subpath, detail, max_depth, max_files, tree_filter)
        except QueryWorkLimitError:
            # Not a failure to serve, and not this outcome (`inventory_outcome`).
            raise
        except InventoryContractError as error:
            # The route's typed 503, as this command says it (inventory_moved.py).
            raise CLIError(inventory_outcome(error).message()) from error


def _note_python_walker(*, stream: bool) -> None:
    """Say, as one `Warning:` line, that this walk is the Python walker's, when the
    command's own `--inventory-provider` names another engine.

    The text report without a filter and the record stream are the Python walker's own
    output (`walk.walk_report`, `walk.stream_dump_lines`), not a provider's projection,
    until they are routed through the inventory runtime (mb-iyu7); JSON and YAML, and a
    filtered report, are the chosen provider's. A choice the environment or `config.yml`
    makes stands for every command there, scripts and probes that walk a folder
    included, so the flag's help and the command-line guide say this rather than a line
    on each such walk.
    """

    selection = provider_selection()
    if selection.provider is InventoryProvider.PYTHON or selection.source != "flag":
        return
    output = "--walk --stream prints its records" if stream else "--walk prints its text report"
    engine = selection.provider.value
    typer.echo(
        f"Warning: {output} from the Python walker, not the {engine} engine chosen "
        f"{selection.origin}; --format json or yaml walks with {engine}.",
        err=True,
    )


def _run_walk(
    root: Path,
    fmt: str,
    stream: bool,
    subpath: str,
    detail: str,
    max_depth: int,
    max_files: int,
    tree_filter: TreeFilter,
) -> None:
    """Execute a validated walk while the command logging scope is active."""

    resolved = root.expanduser().resolve()
    if not resolved.is_dir():
        raise CLIError(f"{resolved} is not a directory")
    if fmt not in FORMATS:
        raise CLIError(f"invalid --format {fmt!r}; expected one of {', '.join(FORMATS)}")
    if subpath and (fmt == "text" or stream):
        raise typer.BadParameter(
            "requires --format json or yaml with --all-at-once",
            param_hint="--path",
        )
    if subpath:
        # A command line spells a directory freely -- `docs`, `docs/`, `./docs`,
        # `.` for the root. The provider boundary takes one canonical key, so
        # the spelling is settled here rather than inside the walk.
        canonical = parse_inventory_path(subpath)
        if canonical is None:
            # Same answer as a symlink that leaves the root below: the target
            # is not somewhere this walk can go, and the two should not report
            # it differently just because one is caught by spelling.
            raise CLIError(f"--path target is outside the served root: {subpath}")
        subpath = canonical
    if subpath:
        target = validate_contained_path(resolved, subpath)
        if not target.is_dir():
            raise CLIError(f"--path target is not a directory: {target}")
    if tree_filter.active and stream:
        # The streaming surface is the walker's record sequence, which the
        # server pushes unfiltered too. Filtering is a property of the tree
        # projection built from those records, not of the records.
        raise typer.BadParameter(
            "requires --all-at-once; the streaming surface is unfiltered",
            param_hint="--type/--age/--min-size/--no-ignored",
        )

    if (fmt == "text" and not tree_filter.active) or stream:
        _note_python_walker(stream=stream)

    if fmt == "text":
        if detail not in DETAIL_LEVELS:
            raise CLIError(
                f"invalid --detail {detail!r}; expected one of {', '.join(DETAIL_LEVELS)}"
            )
        report = (
            filtered_walk_report(
                resolved,
                tree_filter=tree_filter,
                detail=detail,
                max_depth=max_depth,
                max_files=max_files,
            )
            if tree_filter.active
            else walk_report(resolved, detail=detail, max_depth=max_depth, max_files=max_files)
        )
        typer.echo(report, nl=False)
        return

    if stream:
        # True streaming: print each record as the walker yields it.
        async def _emit() -> None:
            async for line in stream_dump_lines(
                resolved, fmt=fmt, max_depth=max_depth, max_files=max_files
            ):
                typer.echo(line)

        asyncio.run(_emit())
        return

    typer.echo(
        dump_tree(
            resolved,
            fmt=fmt,
            subpath=subpath,
            max_depth=max_depth,
            max_files=max_files,
            tree_filter=tree_filter,
        ),
        nl=False,
    )
