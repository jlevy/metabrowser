"""`metab skill`: install, inspect, and remove the bundled Metabrowser agent skill."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any

import typer

from metabrowser.cli.core.options import build_resource_group, prepare_command_context
from metabrowser.cli.core.output import OutputManager, sanitize_terminal_text
from metabrowser.invisible_chars import display_segment


def _shown(path: Path) -> str:
    return display_segment(os.fsencode(path))


def _prepare_skill_context(ctx: typer.Context) -> Any:
    return prepare_command_context(
        ctx,
        allow_cache_dir=False,
        allow_config_dir=False,
        config_dir_error=f"--config-dir is not valid with `{ctx.command_path}`",
    )


def _validate_scope_flags(
    ctx: typer.Context,
    *,
    is_global: bool,
    is_project: bool,
    directory: Path | None,
    claude: bool,
) -> None:
    chosen = int(is_global) + int(is_project) + int(directory is not None)
    if chosen > 1:
        ctx.fail("choose at most one of --global, --project, or --dir")
    if claude and directory is not None:
        ctx.fail("--claude cannot be combined with --dir; use --global or --project")


def _skill_install(
    ctx: typer.Context,
    is_global: Annotated[
        bool,
        typer.Option(
            "--global",
            help="Install into ~/.agents/skills/metabrowser (default).",
        ),
    ] = False,
    is_project: Annotated[
        bool,
        typer.Option(
            "--project",
            help="Install into ./.agents/skills/metabrowser in the current directory.",
        ),
    ] = False,
    directory: Annotated[
        Path | None,
        typer.Option(
            "--dir",
            metavar="<path>",
            help="Skills root directory to install into (creates <path>/metabrowser).",
        ),
    ] = None,
    claude: Annotated[
        bool,
        typer.Option(
            "--claude",
            help="Also link (or copy) into ~/.claude/skills/metabrowser or ./.claude/skills/metabrowser.",
        ),
    ] = False,
    force: Annotated[
        bool,
        typer.Option(
            "--force",
            help="Overwrite a locally modified or unowned metabrowser skill directory.",
        ),
    ] = False,
) -> None:
    """Install or update the bundled metabrowser agent skill."""
    context = _prepare_skill_context(ctx)
    _validate_scope_flags(
        ctx,
        is_global=is_global,
        is_project=is_project,
        directory=directory,
        claude=claude,
    )
    from metabrowser.cli.skill import install_skill

    result = install_skill(
        is_global=is_global,
        is_project=is_project,
        directory=directory,
        claude=claude,
        force=force,
    )
    output = OutputManager(context)

    def _render_text() -> None:
        p = output.stdout_palette
        if result.action == "installed":
            verb = p.success("Installed")
        elif result.action == "updated":
            verb = p.success("Updated")
        else:
            verb = p.dim("Already up to date:")
        if result.action == "unchanged":
            output.text(f"{verb} {_shown(result.path)} ({result.digest[:12]})")
        else:
            output.text(f"{verb} metabrowser skill at {_shown(result.path)} ({result.digest[:12]})")
        if result.claude is not None:
            mode_note = f" ({result.claude.mode})" if result.claude.mode else ""
            output.text(
                f"  claude: {result.claude.action}{mode_note} at {_shown(result.claude.path)}"
            )

    output.data(result.to_json(), _render_text)


def _skill_status(ctx: typer.Context) -> None:
    """Report bundled skill digest and installed global/project status."""
    context = _prepare_skill_context(ctx)
    from metabrowser.cli.skill import skill_status

    report = skill_status()
    output = OutputManager(context)

    def _render_text() -> None:
        p = output.stdout_palette
        output.text(
            f"{p.title('Bundled skill:')} {report.skill} {report.version} "
            f"{p.dim(f'({report.bundled_digest[:12]})')}"
        )
        for loc in report.locations:
            if loc.status == "current":
                badge = p.success("current")
            elif loc.status in {"outdated", "modified", "unmanaged"}:
                badge = p.warn(loc.status)
            else:
                badge = p.dim("not_installed")
            suffix = ""
            if loc.installed_digest is not None:
                suffix = f" {p.dim(f'({loc.installed_digest[:12]})')}"
            if loc.is_symlink and loc.symlink_target is not None:
                safe_target = sanitize_terminal_text(loc.symlink_target)
                suffix += f" {p.dim(f'-> {safe_target}')}"
            output.text(f"  {loc.scope}: {badge}  {_shown(loc.path)}{suffix}")
            if loc.detail:
                output.text(f"    {p.dim(sanitize_terminal_text(loc.detail))}")

    output.data(report.to_json(), _render_text)


def _skill_uninstall(
    ctx: typer.Context,
    is_global: Annotated[
        bool,
        typer.Option(
            "--global",
            help="Remove ~/.agents/skills/metabrowser (default).",
        ),
    ] = False,
    is_project: Annotated[
        bool,
        typer.Option(
            "--project",
            help="Remove ./.agents/skills/metabrowser in the current directory.",
        ),
    ] = False,
    directory: Annotated[
        Path | None,
        typer.Option(
            "--dir",
            metavar="<path>",
            help="Skills root directory containing metabrowser/ to remove.",
        ),
    ] = None,
    claude: Annotated[
        bool,
        typer.Option(
            "--claude",
            help="Also remove ~/.claude/skills/metabrowser or ./.claude/skills/metabrowser.",
        ),
    ] = False,
    force: Annotated[
        bool,
        typer.Option(
            "--force",
            help="Remove a locally modified or unowned metabrowser skill directory.",
        ),
    ] = False,
) -> None:
    """Safely remove an installed metabrowser agent skill directory."""
    context = _prepare_skill_context(ctx)
    _validate_scope_flags(
        ctx,
        is_global=is_global,
        is_project=is_project,
        directory=directory,
        claude=claude,
    )
    from metabrowser.cli.skill import uninstall_skill

    result = uninstall_skill(
        is_global=is_global,
        is_project=is_project,
        directory=directory,
        claude=claude,
        force=force,
    )
    output = OutputManager(context)

    def _render_text() -> None:
        p = output.stdout_palette
        if result.action == "uninstalled":
            output.text(f"{p.success('Removed')} metabrowser skill at {_shown(result.path)}")
        else:
            output.text(f"{p.dim('Not installed:')} {_shown(result.path)}")
        if result.claude is not None:
            output.text(f"  claude: {result.claude.action} at {_shown(result.claude.path)}")

    output.data(result.to_json(), _render_text)


def _skill_show(ctx: typer.Context) -> None:
    """Print the bundled SKILL.md verbatim to stdout."""
    context = _prepare_skill_context(ctx)
    from metabrowser.cli.skill import show_skill_markdown

    bundle, text = show_skill_markdown()
    output = OutputManager(context)
    if output.is_structured:
        output.structured_data(
            {
                "skill": bundle.name,
                "version": bundle.version,
                "digest": bundle.digest,
                "files": list(bundle.file_names),
                "content": text,
            }
        )
        return
    typer.echo(text, nl=False)


def build_skill_command() -> Any:
    return build_resource_group(
        "skill",
        help="Install, inspect, or remove the bundled agent skill (install, status, uninstall, show).",
        subcommands=(
            ("install", _skill_install, True),
            ("status", _skill_status, True),
            ("uninstall", _skill_uninstall, True),
            ("show", _skill_show, True),
        ),
    )
