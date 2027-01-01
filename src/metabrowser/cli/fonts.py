"""CLI handlers for `metab font` (list, show, pull, validate, export, remove)."""

from __future__ import annotations

from pathlib import Path

import typer

from metabrowser.cli.core.context import CommandContext
from metabrowser.cli.core.output import OutputManager, Palette, sanitize_terminal_text
from metabrowser.connectivity import is_manual_offline
from metabrowser.errors import CLIError
from metabrowser.fonts import (
    BUILTIN_FONTSET_IDS,
    DEFAULT_FONTSET_ID,
    FONTSET_MAX_BYTES,
    FontDownloadError,
    FontsetEntry,
    FontsetRegistry,
    export_builtin_fontsets,
    font_cache_root,
    load_builtin_fontset,
    load_builtin_fontset_text,
    packaged_yaml_digest,
    parse_fontset_text,
    pull_fontset,
    read_bounded_file_bytes,
    remove_fontset,
    validate_fontset_text,
)
from metabrowser.fonts.cache import INSTALLED_SUFFIXES, PullResult, installed_dir
from metabrowser.fonts.schema import FONTSET_ID_RE
from metabrowser.home import (
    PrivateFileTooLargeError,
    PrivateStorageError,
    StorageDirectoryError,
    application_cache,
)


def _format_bytes(size: int) -> str:
    if size <= 0:
        return "-"
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _status_style(cell: str, palette: Palette) -> str:
    if cell in {"cached", "system"}:
        return palette.success(cell)
    if cell in {"stale", "not_cached"}:
        return palette.warn(cell)
    if cell == "invalid":
        return palette.error(cell)
    return cell


def _dim_dash(cell: str, palette: Palette) -> str:
    return palette.dim(cell) if cell == "-" else cell


def _looks_like_file_target(target: str) -> bool:
    if "/" in target or "\\" in target:
        return True
    lower = target.lower()
    if lower.endswith((".yml", ".yaml", ".json")):
        return True
    return Path(target).is_file()


def _registry(cache_root: Path | None = None, *, allow_loopback: bool = False) -> FontsetRegistry:
    try:
        base = cache_root if cache_root is not None else application_cache()
    except StorageDirectoryError as error:
        raise CLIError(str(error)) from error
    return FontsetRegistry(cache_root=base, allow_loopback=allow_loopback)


def list_fontsets(
    *,
    output: OutputManager | None = None,
    cache_root: Path | None = None,
    allow_loopback: bool = False,
) -> None:
    """List curated built-in and custom installed fontsets with cache status."""

    out = output if output is not None else OutputManager(CommandContext())
    registry = _registry(cache_root, allow_loopback=allow_loopback)
    entries = registry.list_entries()
    payload = {
        "default": DEFAULT_FONTSET_ID,
        "cache_dir": str(font_cache_root(registry.cache_root)),
        "fontsets": [entry.to_api_dict() for entry in entries],
    }

    if out.is_structured:
        out.structured_data(payload)
        return

    rows: list[list[str]] = []
    for entry in entries:
        active = entry.effective_fontset
        delivery = active.delivery if active is not None else "cached"
        origin = (
            "builtin (edited)"
            if (entry.builtin and entry.edited)
            else ("builtin" if entry.builtin else "custom")
        )
        default_mark = f"{entry.id}*" if entry.id == DEFAULT_FONTSET_ID else entry.id
        rows.append(
            [
                default_mark,
                entry.label,
                origin,
                delivery,
                entry.status,
                _format_bytes(entry.cached_bytes),
            ]
        )
    out.table(
        ["ID", "LABEL", "SOURCE", "DELIVERY", "STATUS", "SIZE"],
        rows,
        alignments=("left", "left", "left", "left", "left", "right"),
        cell_styles=(
            lambda cell, pal: pal.command(cell),
            lambda cell, _pal: cell,
            lambda cell, pal: pal.dim(cell) if cell == "builtin" else pal.option(cell),
            lambda cell, pal: pal.dim(cell),
            _status_style,
            _dim_dash,
        ),
    )
    pal = out.stdout_palette
    out.text("")
    out.text(f"{pal.dim('Default:')} {DEFAULT_FONTSET_ID} (*)")
    out.text(
        f"{pal.dim('Cache:')}   {sanitize_terminal_text(str(font_cache_root(registry.cache_root)))}"
    )
    for entry in entries:
        if entry.errors:
            out.text(
                f"{pal.error('invalid')} {entry.id}: "
                + "; ".join(sanitize_terminal_text(msg) for msg in entry.errors)
            )


def show_fontset(
    fontset_id: str,
    *,
    output: OutputManager | None = None,
    cache_root: Path | None = None,
    allow_loopback: bool = False,
) -> None:
    """Show detailed metadata, roles, weights, and editable cache path for one fontset."""

    out = output if output is not None else OutputManager(CommandContext())
    registry = _registry(cache_root, allow_loopback=allow_loopback)
    entry = registry.get(fontset_id)
    if entry is None:
        available = ", ".join(item.id for item in registry.list_entries())
        raise CLIError(f"unknown fontset {fontset_id!r}. Available: {available}")

    if out.is_structured:
        out.structured_data(entry.to_api_dict())
        return

    pal = out.stdout_palette
    safe = sanitize_terminal_text
    active = entry.effective_fontset
    out.text(f"{pal.dim('id:')}          {pal.command(safe(entry.id))}")
    out.text(f"{pal.dim('label:')}       {safe(entry.label)}")
    if entry.description:
        out.text(f"{pal.dim('description:')} {safe(entry.description)}")
    out.text(
        f"{pal.dim('source:')}      {'builtin' if entry.builtin else 'custom'}"
        + (" (edited)" if entry.edited else "")
    )
    out.text(f"{pal.dim('status:')}      {_status_style(entry.status, pal)}")
    out.text(f"{pal.dim('cached:')}      {_format_bytes(entry.cached_bytes)}")
    out.text(f"{pal.dim('etag:')}        {entry.etag}")
    if entry.installed_path is not None:
        out.text(f"{pal.dim('yaml path:')}   {safe(str(entry.installed_path))}")
    if entry.errors:
        out.text("")
        out.text(pal.error("validation errors:"))
        for err in entry.errors:
            out.text(f"  - {safe(err)}")
    if active is not None:
        out.text("")
        out.text(pal.title("roles:"))
        for role_name in ("sans", "serif", "mono"):
            role = active.roles.by_name(role_name)
            extras: list[str] = []
            if role.variable_weight:
                extras.append("VF")
            if role.size_adjust:
                extras.append(f"size={role.size_adjust}")
            if role.stretch:
                extras.append(f"stretch={role.stretch}")
            if role.feature_settings:
                extras.append(f"features={role.feature_settings}")
            if role.overrides:
                ov_desc = ", ".join(
                    f"{ov.family} [{ov.unicode_range}"
                    + (f", {ov.size_adjust}" if ov.size_adjust else "")
                    + "]"
                    for ov in role.overrides
                )
                extras.append(f"overrides={ov_desc}")
            suffix = f" ({', '.join(extras)})" if extras else ""
            out.text(f"  {pal.dim(role_name + ':')} {safe(role.family)}{suffix}")
        w = active.weights
        out.text("")
        out.text(pal.title("weights:"))
        out.text(
            f"  sans: light={w.sans_light} regular={w.sans_regular} "
            f"medium={w.sans_medium} bold={w.sans_bold}"
        )
        out.text(
            f"  prose: regular={w.prose_regular} headings={w.prose_headings} bold={w.prose_bold}"
        )
        out.text(f"  mono: regular={w.mono_regular} bold={w.mono_bold}")


def _pull_result_dict(result: PullResult) -> dict[str, object]:
    return {
        "id": result.fontset_id,
        "status": result.status,
        "downloaded_bytes": result.downloaded_bytes,
        "total_bytes": result.total_bytes,
        "face_count": result.face_count,
        "installed_path": str(result.installed_path) if result.installed_path is not None else None,
        "manifest_path": str(result.manifest_path) if result.manifest_path is not None else None,
        "swept_blobs": list(result.swept_blobs),
    }


def _pull_one_entry(
    entry: FontsetEntry,
    *,
    cache_root: Path,
    force: bool,
    reset: bool,
    allow_loopback: bool,
) -> PullResult:
    if reset:
        if entry.id not in BUILTIN_FONTSET_IDS:
            raise CLIError(f"--reset applies only to curated built-in fontsets, not {entry.id!r}")
        stock_text = load_builtin_fontset_text(entry.id)
        stock_model = load_builtin_fontset(entry.id)
        if stock_model.delivery == "system":
            remove_fontset(entry.id, cache_root=cache_root)
            return PullResult(
                fontset_id=entry.id,
                status="system",
                downloaded_bytes=0,
                total_bytes=0,
                face_count=0,
                manifest_path=None,
                installed_path=None,
            )
        return pull_fontset(
            stock_model,
            cache_root=cache_root,
            source_yaml_text=stock_text,
            packaged_sha256=packaged_yaml_digest(stock_text),
            materialize_installed=True,
            overwrite_installed=True,
            force=force,
            allow_loopback=allow_loopback,
        )

    if entry.status == "invalid" or entry.fontset is None:
        details = "; ".join(entry.errors) if entry.errors else "validation failed"
        hint = (
            f" Run `metab font pull {entry.id} --reset` to restore built-in defaults."
            if entry.builtin
            else ""
        )
        raise CLIError(f"fontset {entry.id!r} has validation errors: {details}.{hint}")

    source_text = (
        load_builtin_fontset_text(entry.id) if entry.builtin and not entry.edited else None
    )
    return pull_fontset(
        entry.fontset,
        cache_root=cache_root,
        source_yaml_text=source_text,
        packaged_sha256=packaged_yaml_digest(source_text) if source_text is not None else None,
        materialize_installed=True,
        overwrite_installed=False,
        require_installed=source_text is None,
        force=force,
        allow_loopback=allow_loopback,
    )


def pull_fontsets(
    ctx: typer.Context,
    *,
    target: str | None,
    pull_all: bool,
    builtins_only: bool,
    force: bool,
    reset: bool,
    output: OutputManager | None = None,
    cache_root: Path | None = None,
    allow_loopback: bool = False,
) -> None:
    """Download `.woff2` blobs into the local font cache for one target or all fontsets."""

    if bool(target) == pull_all:
        ctx.fail("provide either a fontset ID/file path or --all (not both)")
    if builtins_only and (not pull_all or reset):
        ctx.fail("--builtins-only requires --all and cannot be combined with --reset")

    out = output if output is not None else OutputManager(CommandContext())
    registry = _registry(cache_root, allow_loopback=allow_loopback)
    results: list[dict[str, object]] = []
    errors: list[dict[str, str]] = []

    if target is not None and _looks_like_file_target(target):
        if reset:
            ctx.fail("--reset cannot be combined with a local file path")
        path = Path(target)
        if not path.is_file():
            raise CLIError(f"fontset file not found: {target}")
        try:
            raw_text = read_bounded_file_bytes(path, FONTSET_MAX_BYTES).decode("utf-8-sig")
            fontset = parse_fontset_text(raw_text, allow_loopback=allow_loopback)
        except (OSError, UnicodeDecodeError, ValueError) as error:
            raise CLIError(f"invalid fontset file {target}: {error}") from error
        if fontset.delivery != "system" and is_manual_offline():
            raise CLIError("cannot download fonts while offline (METABROWSER_OFFLINE is set)")
        try:
            # Passing the editable file itself is a pull of that definition.
            # Importing a separate file explicitly replaces the installed copy.
            source = path.resolve()
            importing = not (
                source.parent == installed_dir(registry.cache_root).resolve()
                and any(source.name == f"{fontset.id}{suffix}" for suffix in INSTALLED_SUFFIXES)
            )
            pulled = pull_fontset(
                fontset,
                cache_root=registry.cache_root,
                source_yaml_text=raw_text,
                materialize_installed=importing,
                overwrite_installed=importing,
                require_installed=not importing,
                force=force,
                allow_loopback=allow_loopback,
            )
            results.append(_pull_result_dict(pulled))
        except (FontDownloadError, PrivateStorageError, OSError, PrivateFileTooLargeError) as error:
            errors.append({"id": fontset.id, "error": str(error)})
    else:
        if pull_all:
            if reset:
                selected = [
                    entry for entry in registry.list_entries() if entry.id in BUILTIN_FONTSET_IDS
                ]
            else:
                selected = [
                    entry
                    for entry in registry.list_entries()
                    if (not builtins_only or (entry.builtin and not entry.edited))
                    and (
                        entry.effective_fontset is None
                        or entry.effective_fontset.delivery != "system"
                    )
                ]
        else:
            assert target is not None
            entry = registry.get(target)
            if entry is None:
                available = ", ".join(item.id for item in registry.list_entries())
                raise CLIError(f"unknown fontset {target!r}. Available: {available}")
            selected = [entry]

        offline = is_manual_offline()
        for entry in selected:
            needs_download = (
                reset
                and entry.id in BUILTIN_FONTSET_IDS
                and load_builtin_fontset(entry.id).delivery != "system"
            ) or (
                not reset
                and entry.fontset is not None
                and entry.fontset.delivery != "system"
                and (force or entry.status != "cached")
            )
            if offline and needs_download:
                errors.append(
                    {
                        "id": entry.id,
                        "error": "cannot download fonts while offline (METABROWSER_OFFLINE is set)",
                    }
                )
                continue
            try:
                pulled = _pull_one_entry(
                    entry,
                    cache_root=registry.cache_root,
                    force=force,
                    reset=reset,
                    allow_loopback=allow_loopback,
                )
                results.append(_pull_result_dict(pulled))
            except (
                FontDownloadError,
                CLIError,
                PrivateStorageError,
                OSError,
                PrivateFileTooLargeError,
            ) as error:
                errors.append({"id": entry.id, "error": str(error)})

    if out.is_structured:
        out.structured_data({"results": results, "errors": errors})
        if errors:
            raise typer.Exit(code=1)
        return

    pal = out.stdout_palette
    safe = sanitize_terminal_text
    for item in results:
        fid = str(item["id"])
        status = str(item["status"])
        total = int(item["total_bytes"])  # type: ignore[arg-type]
        downloaded = int(item["downloaded_bytes"])  # type: ignore[arg-type]
        faces = int(item["face_count"])  # type: ignore[arg-type]
        if status == "system":
            out.text(f"{pal.command(fid)}  {pal.dim('system (no download required)')}")
        elif downloaded > 0:
            out.text(
                f"{pal.command(fid)}  {pal.success('pulled')}  {faces} faces, "
                f"{_format_bytes(downloaded)} downloaded ({_format_bytes(total)} cached)"
            )
        else:
            out.text(
                f"{pal.command(fid)}  {pal.success('up to date')}  {faces} faces, "
                f"{_format_bytes(total)} cached"
            )
        inst_path = item.get("installed_path")
        if inst_path:
            out.text(f"  {pal.dim('yaml:')} {safe(str(inst_path))}")
    for err in errors:
        typer.echo(f"{pal.error('failed')} {safe(err['id'])}: {safe(err['error'])}", err=True)
    if errors:
        raise typer.Exit(code=1)


def validate_fontset_command(
    target: str,
    *,
    output: OutputManager | None = None,
    cache_root: Path | None = None,
    allow_loopback: bool = False,
) -> None:
    """Validate a `.fontset.yml` / `.fontset.json` file or installed fontset id."""

    out = output if output is not None else OutputManager(CommandContext())
    raw_text: str
    resolved_label: str

    expected_id: str | None = None
    read_error: str | None = None

    if _looks_like_file_target(target):
        path = Path(target)
        if not path.is_file():
            raise CLIError(f"fontset file not found: {target}")
        resolved_label = str(path)
        try:
            raw_text = read_bounded_file_bytes(path, FONTSET_MAX_BYTES).decode("utf-8-sig")
        except (OSError, UnicodeDecodeError, ValueError) as error:
            raw_text = ""
            read_error = f"cannot read fontset file: {error}"
    else:
        registry = _registry(cache_root, allow_loopback=allow_loopback)
        entry = registry.get(target)
        if entry is None:
            raise CLIError(f"unknown fontset id or file path: {target!r}")
        expected_id = entry.id
        if entry.installed_path is not None and entry.installed_path.is_file():
            resolved_label = str(entry.installed_path)
            try:
                raw_text = read_bounded_file_bytes(
                    entry.installed_path, FONTSET_MAX_BYTES, nofollow=True
                ).decode("utf-8-sig")
            except (
                OSError,
                UnicodeDecodeError,
                ValueError,
                PrivateStorageError,
                PrivateFileTooLargeError,
            ) as error:
                raw_text = ""
                read_error = f"cannot read fontset file: {error}"
        else:
            raw_text = load_builtin_fontset_text(entry.id)
            resolved_label = f"builtin:{entry.id}"

    if read_error is not None:
        fontset, errors = None, [read_error]
    else:
        fontset, errors = validate_fontset_text(raw_text, allow_loopback=allow_loopback)
        if fontset is not None and expected_id is not None and fontset.id != expected_id:
            errors.append(
                f"id: file is named {expected_id!r} in cache but declares id {fontset.id!r}"
            )
            fontset = None
    valid = fontset is not None and not errors
    payload = {
        "valid": valid,
        "target": resolved_label,
        "id": fontset.id if fontset is not None else None,
        "label": fontset.label if fontset is not None else None,
        "delivery": fontset.delivery if fontset is not None else None,
        "errors": errors,
    }
    if out.is_structured:
        out.structured_data(payload)
        if not valid:
            raise typer.Exit(code=1)
        return

    pal = out.stdout_palette
    safe = sanitize_terminal_text
    if valid:
        assert fontset is not None
        out.text(
            f"{pal.success('valid')} {pal.command(safe(fontset.id))} "
            f"({safe(fontset.label)}, {fontset.delivery})  {pal.dim(safe(resolved_label))}"
        )
        return
    typer.echo(f"{pal.error('invalid')} {safe(resolved_label)}", err=True)
    for err in errors:
        typer.echo(f"  - {safe(err)}", err=True)
    raise typer.Exit(code=1)


def export_fontsets(
    *,
    output: OutputManager | None = None,
) -> None:
    """Export all validated curated built-in fontset definitions as deterministic JSON or YAML."""

    out = output if output is not None else OutputManager(CommandContext(output_format="json"))
    if not out.is_structured:
        raise CLIError("font export requires a structured output format (json or yaml)")
    try:
        payload = export_builtin_fontsets()
    except (OSError, ValueError) as error:
        raise CLIError(f"failed to export built-in fontsets: {error}") from error
    out.structured_data(payload)


def remove_fontset_command(
    fontset_id: str,
    *,
    output: OutputManager | None = None,
    cache_root: Path | None = None,
) -> None:
    """Remove a fontset's cached manifest, editable YAML, and unreferenced `.woff2` blobs."""

    if FONTSET_ID_RE.fullmatch(fontset_id) is None:
        raise CLIError(f"invalid fontset id: {fontset_id!r}")
    out = output if output is not None else OutputManager(CommandContext())
    registry = _registry(cache_root)
    result = remove_fontset(fontset_id, cache_root=registry.cache_root)

    if (
        not result.removed_manifest
        and not result.removed_installed
        and fontset_id not in BUILTIN_FONTSET_IDS
    ):
        raise CLIError(f"fontset {fontset_id!r} is not installed or cached")

    payload = {
        "id": result.fontset_id,
        "removed_manifest": result.removed_manifest,
        "removed_installed": result.removed_installed,
        "swept_blobs": list(result.swept_blobs),
    }
    if out.is_structured:
        out.structured_data(payload)
        return

    pal = out.stdout_palette
    if result.removed_manifest or result.removed_installed:
        suffix = (
            f" ({len(result.swept_blobs)} unreferenced blob(s) swept)" if result.swept_blobs else ""
        )
        out.text(f"{pal.success('removed')} {pal.command(fontset_id)}{suffix}")
    else:
        out.text(f"{pal.dim('already uncached:')} {pal.command(fontset_id)}")
