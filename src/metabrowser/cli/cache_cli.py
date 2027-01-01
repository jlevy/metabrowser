"""Local CLI entry points for inspecting or cleaning the repository cache."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import typer

from metabrowser.cache.identity import is_slug, is_store_key
from metabrowser.cache.mount_locality import resolve_cache_filesystem
from metabrowser.cli.cache_maintenance import (
    CacheMaintenanceError,
    CacheResult,
    CleanupResult,
    EntryResult,
    SizeResult,
    cache_cleanup,
    cache_inventory,
)
from metabrowser.cli.core.context import CommandContext
from metabrowser.cli.core.output import OutputManager, sanitize_terminal_text
from metabrowser.cli.walk_cli import parse_min_size
from metabrowser.errors import CLIError
from metabrowser.home import PrivateStorageError, StorageDirectoryError


def _age_cutoff(ctx: typer.Context, value: str | None) -> str | None:
    if value is None:
        return None
    if re.fullmatch(r"[1-9][0-9]*d", value, flags=re.ASCII) is None:
        ctx.fail("--older-than takes a positive number of whole days, such as 30d")
    try:
        cutoff = datetime.now(UTC) - timedelta(days=int(value[:-1]))
    except (OverflowError, ValueError):
        ctx.fail("--older-than exceeds the supported date range")
    return cutoff.isoformat().replace("+00:00", "Z")


def _validate_selection(
    ctx: typer.Context,
    *,
    sources: Sequence[str],
    stores: Sequence[str],
    threshold: bool,
    all_entries: bool,
    fonts_only: bool,
    apply: bool,
    admit_legacy: bool,
) -> None:
    if sum((bool(sources or stores), threshold, all_entries, fonts_only)) != 1:
        ctx.fail(
            "--cache-clean requires one selection: --source/--store, "
            "--older-than/--min-size, --fonts, or --all"
        )
    if admit_legacy and not (all_entries and apply):
        ctx.fail("--admit-legacy requires --all --apply")
    for source in sources:
        if not is_slug(source):
            ctx.fail("--source requires an exact source slug from --cache-list")
    for store in stores:
        if not is_store_key(store):
            ctx.fail("--store requires an exact store key from --cache-list")


def _metric(summary: SizeResult) -> str:
    allocated = summary["allocated_bytes"]
    return "unknown allocation" if allocated is None else f"{allocated:,} bytes allocated"


def _echo_relationships(row: EntryResult, output: OutputManager) -> None:
    if row["kind"] == "source" and row["store_key"]:
        output.text(f"  Store: {sanitize_terminal_text(row['store_key'])}")
    if row["source_slugs"]:
        slugs = ", ".join(sanitize_terminal_text(slug) for slug in row["source_slugs"])
        output.text(f"  Sources: {slugs}")


def _echo_cache_report(
    report: CacheResult,
    *,
    cleanup: CleanupResult | None,
    output: OutputManager,
) -> None:
    p = output.stdout_palette
    safe = sanitize_terminal_text
    output.text(f"{p.title('Cache:')} {safe(report['cache_root'])}")
    output.text(f"{p.dim('Status:')} {report['status']}")
    output.text(f"{p.dim('Layout:')} {report['layout'] or 'none'} ({report['admission']})")
    fs = report["filesystem"]
    if cleanup is None or not fs["sqlite_wal_safe"] or fs["relocated_from"] is not None:
        fs_kind = fs["fs_type"] or "unknown"
        fs_mount = f" on {safe(fs['mount_point'])}" if fs["mount_point"] else ""
        wal_label = (
            "SQLite WAL safe"
            if fs["sqlite_wal_safe"]
            else f"SQLite WAL unsupported ({fs['classification']})"
        )
        output.text(f"{p.dim('Filesystem:')} {safe(fs_kind)}{fs_mount} ({wal_label})")
        if fs["relocated_from"]:
            output.text(f"{p.dim('Relocated from:')} {safe(fs['relocated_from'])}")
        if fs["remedy"]:
            output.text(f"{p.dim('Reconfigure:')} {safe(fs['remedy'])}")
    output.text(f"{p.dim('Total:')} {_metric(report['total'])}")
    output.text(f"{p.dim('Matching:')} {_metric(report['matching'])}")
    output.text(f"{p.dim('Staging:')} {_metric(report['staging'])}")
    output.text(f"{p.dim('Plugins:')} {_metric(report['plugins'])}")
    output.text(f"{p.dim('Fonts:')} {_metric(report['fonts'])}")
    output.text(f"{p.dim('Pending cleanup:')} {_metric(report['pending_cleanup'])}")
    if cleanup is None:
        for row in report["entries"]:
            timestamp = row["timestamp"] or "unknown activity"
            basis = f" ({row['timestamp_basis']})" if row["timestamp_basis"] else ""
            output.text(
                f"{p.command(row['kind'])} {safe(row['key'])}  {_metric(row)}  {timestamp}{basis}"
                f"  {row['health']}, {row['attachment']}"
            )
            if row["display_url"]:
                output.text(f"  {safe(row['display_url'])}")
            _echo_relationships(row, output)
            for detail in row["diagnostics"]:
                output.text(f"  {safe(detail)}")
    else:
        entries: dict[tuple[str, str], EntryResult] = {
            (row["kind"], row["key"]): row for row in report["entries"]
        }
        for target in cleanup["selected"]:
            output.text(f"Selected: {target['kind']} {safe(target['key'])}  {_metric(target)}")
            entry = entries.get((target["kind"], target["key"]))
            if entry is not None and not target["detached"]:
                _echo_relationships(entry, output)
        for rows, label in (
            (cleanup["excluded"], "Excluded"),
            (cleanup["removed"], "Removed"),
            (cleanup["remaining"], "Remaining"),
        ):
            for row in rows:
                output.text(f"{label}: {row['kind']} {safe(row['key'])}  {_metric(row)}")
        for consequence in cleanup["consequences"]:
            output.text(safe(consequence))
        if cleanup["error"]:
            prefix = "Apply blocked" if report["status"] == "preview" else "Error"
            output.text(f"{prefix}: {safe(cleanup['error'])}")
        elif report["status"] == "preview":
            output.text("Preview only. Use --apply to permanently remove the selection.")
    for diagnostic in report["diagnostics"]:
        output.text(safe(diagnostic))
    if report["incomplete"]:
        output.text("Some cache information could not be verified.")


def run_cache_command(
    ctx: typer.Context,
    *,
    clean: bool,
    older_than: str | None,
    min_size: str | None,
    sources: Sequence[str],
    stores: Sequence[str],
    all_entries: bool,
    fonts_only: bool = False,
    apply: bool,
    admit_legacy: bool,
    output: OutputManager | None = None,
) -> None:
    if min_size is not None and not min_size.strip():
        ctx.fail("--min-size requires bytes or a k/m/g suffix")
    cutoff = _age_cutoff(ctx, older_than)
    minimum = parse_min_size(min_size) if min_size is not None else None
    cleanup: CleanupResult | None = None
    result: CacheResult
    try:
        fs_report = resolve_cache_filesystem(emit_warning=False)
        if clean:
            _validate_selection(
                ctx,
                sources=sources,
                stores=stores,
                threshold=cutoff is not None or minimum is not None,
                all_entries=all_entries,
                fonts_only=fonts_only,
                apply=apply,
                admit_legacy=admit_legacy,
            )
            cleanup = cache_cleanup(
                fs_report.path,
                sources=sources,
                stores=stores,
                cutoff=cutoff,
                min_size=minimum,
                all_entries=all_entries,
                fonts_only=fonts_only,
                apply=apply,
                admit_legacy=admit_legacy,
                filesystem=fs_report,
            )
            result = cleanup
        else:
            result = cache_inventory(
                fs_report.path, cutoff=cutoff, min_size=minimum, filesystem=fs_report
            )
    except (CacheMaintenanceError, PrivateStorageError, StorageDirectoryError) as error:
        raise CLIError(str(error)) from error
    out = output if output is not None else OutputManager(CommandContext())
    out.data(result, lambda: _echo_cache_report(result, cleanup=cleanup, output=out))
    if result["status"] == "incomplete":
        raise typer.Exit(1)
