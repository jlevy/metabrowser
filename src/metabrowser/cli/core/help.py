"""Unboxed, grouped, tbd-style help formatting for Click/Typer commands."""

from __future__ import annotations

import shutil
import sys
from collections.abc import Sequence
from typing import Any, Final

import typer
import typer.core

from metabrowser.cli.core.context import ColorChoice, color_option_from_argv, get_command_context
from metabrowser.cli.core.output import Palette, create_palette

# Maximum help width in columns, matching tbd's 88-char readability cap.
MAX_HELP_WIDTH: Final = 88

# Option parameter names treated as Global Options across every command/group.
GLOBAL_OPTION_NAMES: Final[frozenset[str]] = frozenset(
    {
        "as_json",
        "color",
        "cache_dir",
        "config_dir",
        "log_level",
        "show_version",
        "help",
    }
)


def _help_width() -> int:
    columns = shutil.get_terminal_size(fallback=(MAX_HELP_WIDTH, 24)).columns
    return max(60, min(columns, MAX_HELP_WIDTH))


def _help_palette(ctx: Any) -> Palette:
    color: ColorChoice
    as_json = False
    root = ctx.find_root()
    if hasattr(root, "obj") and root.obj is not None and hasattr(root.obj, "color"):
        color = root.obj.color
        as_json = bool(getattr(root.obj, "as_json", False))
    else:
        color = color_option_from_argv()
    is_tty = bool(getattr(sys.stdout, "isatty", lambda: False)())
    return create_palette(color, is_tty=is_tty, as_json=as_json)


def _format_option_records(
    params: Sequence[Any],
    ctx: Any,
    formatter: Any,
    *,
    is_root: bool,
    palette: Palette,
) -> None:
    local_opts: list[tuple[str, str]] = []
    global_opts: list[tuple[str, str]] = []
    for param in params:
        record = param.get_help_record(ctx)
        if record is None:
            continue
        opt_label, opt_help = record
        styled_label = palette.option(opt_label)
        if param.name in GLOBAL_OPTION_NAMES:
            global_opts.append((styled_label, opt_help))
        else:
            local_opts.append((styled_label, opt_help))

    if is_root:
        combined = [*local_opts, *global_opts]
        if combined:
            with formatter.section(palette.title("Global Options")):
                formatter.write_dl(combined)
        return

    if local_opts:
        with formatter.section(palette.title("Options")):
            formatter.write_dl(local_opts)
    if global_opts:
        with formatter.section(palette.title("Global Options")):
            formatter.write_dl(global_opts)


class MetabCommand(typer.core.TyperCommand):
    """Leaf command with unboxed help, 88-col cap, and separated Global Options."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs["rich_markup_mode"] = None
        super().__init__(*args, **kwargs)

    def make_context(
        self,
        info_name: str | None,
        args: list[str],
        parent: Any = None,
        **extra: Any,
    ) -> Any:
        extra.setdefault("max_content_width", _help_width())
        extra.setdefault("terminal_width", _help_width())
        return super().make_context(info_name, args, parent=parent, **extra)

    def format_options(self, ctx: Any, formatter: Any) -> None:
        palette = _help_palette(ctx)
        _format_option_records(
            self.get_params(ctx),
            ctx,
            formatter,
            is_root=False,
            palette=palette,
        )

    def format_usage(self, ctx: Any, formatter: Any) -> None:
        pieces = self.collect_usage_pieces(ctx)
        formatter.write_usage(ctx.command_path, " ".join(pieces))


class MetabGroup(typer.core.TyperGroup):
    """Command group with grouped help sections and concise bare-group help."""

    command_groups: Sequence[tuple[str, Sequence[str]]] = ()

    def __init__(
        self,
        *args: Any,
        command_groups: Sequence[tuple[str, Sequence[str]]] = (),
        **kwargs: Any,
    ) -> None:
        kwargs["rich_markup_mode"] = None
        super().__init__(*args, **kwargs)
        if command_groups:
            self.command_groups = tuple((title, tuple(names)) for title, names in command_groups)

    def make_context(
        self,
        info_name: str | None,
        args: list[str],
        parent: Any = None,
        **extra: Any,
    ) -> Any:
        extra.setdefault("max_content_width", _help_width())
        extra.setdefault("terminal_width", _help_width())
        ctx = super().make_context(info_name, args, parent=parent, **extra)
        get_command_context(ctx)
        return ctx

    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
        if not args and self.no_args_is_help and not ctx.resilient_parsing:
            typer.echo(ctx.get_help(), color=ctx.color)
            ctx.exit(0)
        return super().parse_args(ctx, args)

    def format_options(self, ctx: Any, formatter: Any) -> None:
        palette = _help_palette(ctx)
        _format_option_records(
            self.get_params(ctx),
            ctx,
            formatter,
            is_root=ctx.parent is None,
            palette=palette,
        )
        self.format_commands(ctx, formatter)

    def format_commands(self, ctx: Any, formatter: Any) -> None:
        palette = _help_palette(ctx)
        all_names = list(self.list_commands(ctx))
        visible: dict[str, Any] = {}
        for name in all_names:
            cmd = self.get_command(ctx, name)
            if cmd is not None and not cmd.hidden:
                visible[name] = cmd
        if not visible:
            return

        max_name_len = max(len(name) for name in visible)
        limit = max(20, formatter.width - 6 - max_name_len)

        def write_group(heading: str, names: Sequence[str]) -> None:
            rows: list[tuple[str, str]] = []
            for name in names:
                cmd = visible.get(name)
                if cmd is None:
                    continue
                short_help = cmd.get_short_help_str(limit=limit)
                padded = name.ljust(max_name_len)
                rows.append((palette.command(padded), short_help))
            if rows:
                with formatter.section(palette.title(heading)):
                    formatter.write_dl(rows)

        if self.command_groups:
            seen: set[str] = set()
            for heading, names in self.command_groups:
                write_group(heading, names)
                seen.update(names)
            remaining = [name for name in visible if name not in seen]
            if remaining:
                write_group("Commands", remaining)
            return

        write_group("Commands", list(visible.keys()))

    def format_epilog(self, ctx: Any, formatter: Any) -> None:
        if not self.epilog:
            return
        formatter.write_paragraph()
        for line in self.epilog.splitlines():
            formatter.write(f"{line}\n")
