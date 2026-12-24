"""Unified terminal output, semantic ANSI styling, JSON/YAML serialization, and tables."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import typer

from metabrowser.cli.core.context import (
    ColorChoice,
    CommandContext,
    OutputFormat,
    StructuredFormat,
    should_colorize,
)
from metabrowser.invisible_chars import display_segment

type ColumnAlign = Literal["left", "right"]
type CellStyler = Callable[[str, Palette], str]


def _ansi(code: str, text: str, *, enabled: bool) -> str:
    return f"\x1b[{code}m{text}\x1b[0m" if enabled else text


def sanitize_terminal_text(text: str) -> str:
    """Escape control, ANSI/CSI, and bidi-override characters before terminal rendering."""
    return display_segment(text.encode("utf-8", "surrogateescape"))


@dataclass(frozen=True, slots=True)
class Palette:
    """Semantic terminal styling functions; no-ops when color is disabled."""

    enabled: bool

    def bold(self, text: str) -> str:
        return _ansi("1", text, enabled=self.enabled)

    def dim(self, text: str) -> str:
        return _ansi("2", text, enabled=self.enabled)

    def title(self, text: str) -> str:
        return _ansi("1;36", text, enabled=self.enabled)

    def command(self, text: str) -> str:
        return _ansi("32", text, enabled=self.enabled)

    def option(self, text: str) -> str:
        return _ansi("33", text, enabled=self.enabled)

    def success(self, text: str) -> str:
        return _ansi("32", text, enabled=self.enabled)

    def warn(self, text: str) -> str:
        return _ansi("33", text, enabled=self.enabled)

    def error(self, text: str) -> str:
        return _ansi("31", text, enabled=self.enabled)


def create_palette(
    color: ColorChoice,
    *,
    is_tty: bool,
    structured: bool = False,
    output_format: OutputFormat | None = None,
) -> Palette:
    return Palette(
        enabled=should_colorize(
            color,
            is_tty=is_tty,
            structured=structured,
            output_format=output_format,
        )
    )


def format_json(payload: Any, *, sort_keys: bool = False, ensure_ascii: bool = False) -> str:
    """Serialize *payload* as a formatted JSON document string."""
    return json.dumps(payload, indent=2, ensure_ascii=ensure_ascii, sort_keys=sort_keys)


def format_yaml(payload: Any, *, sort_keys: bool = False) -> str:
    """Serialize *payload* as a formatted YAML document string (lazy-imports PyYAML)."""
    import yaml

    return yaml.safe_dump(
        payload,
        sort_keys=sort_keys,
        default_flow_style=False,
        allow_unicode=True,
    ).rstrip("\n")


def format_structured(
    payload: Any,
    fmt: StructuredFormat,
    *,
    sort_keys: bool = False,
    ensure_ascii: bool = False,
) -> str:
    """Serialize *payload* in the requested structured format (`json` or `yaml`)."""
    if fmt == "yaml":
        return format_yaml(payload, sort_keys=sort_keys)
    if fmt == "json":
        return format_json(payload, sort_keys=sort_keys, ensure_ascii=ensure_ascii)
    raise ValueError(f"unsupported structured format: {fmt!r}")


def render_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    palette: Palette | None = None,
    alignments: Sequence[ColumnAlign] | None = None,
    cell_styles: Sequence[CellStyler | None] | None = None,
    column_gap: int = 2,
) -> str:
    """Render an aligned table without trailing spaces, preserving alignment with ANSI styles.

    Cell text is sanitized for control/invisible characters before measuring widths so
    embedded escapes cannot inject terminal sequences or corrupt column edges.
    """
    column_count = len(headers)
    if column_count == 0:
        if rows:
            raise ValueError("render_table received rows without headers")
        return ""
    if alignments is not None and len(alignments) != column_count:
        raise ValueError(
            f"alignments length ({len(alignments)}) must match headers ({column_count})"
        )
    if cell_styles is not None and len(cell_styles) != column_count:
        raise ValueError(
            f"cell_styles length ({len(cell_styles)}) must match headers ({column_count})"
        )

    safe_headers = [sanitize_terminal_text(header) for header in headers]
    safe_rows: list[list[str]] = []
    for row_index, row in enumerate(rows):
        if len(row) != column_count:
            raise ValueError(f"row {row_index} has {len(row)} cells, expected {column_count}")
        safe_rows.append([sanitize_terminal_text(cell) for cell in row])

    widths = [len(header) for header in safe_headers]
    for row in safe_rows:
        for idx, cell in enumerate(row):
            if len(cell) > widths[idx]:
                widths[idx] = len(cell)

    resolved_align: tuple[ColumnAlign, ...] = (
        tuple(alignments) if alignments is not None else ("left",) * column_count
    )
    resolved_styles: tuple[CellStyler | None, ...] = (
        tuple(cell_styles) if cell_styles is not None else (None,) * column_count
    )
    gap = " " * column_gap
    active_palette = palette if palette is not None else Palette(enabled=False)

    def _format_row(
        cells: Sequence[str],
        styles: Sequence[CellStyler | None],
    ) -> str:
        # Omit trailing empty cells so rows with empty final columns never emit trailing spaces.
        last_non_empty = -1
        for idx in range(column_count - 1, -1, -1):
            if cells[idx]:
                last_non_empty = idx
                break
        if last_non_empty == -1:
            return ""
        parts: list[str] = []
        for idx in range(last_non_empty + 1):
            raw = cells[idx]
            width = widths[idx]
            align = resolved_align[idx]
            style = styles[idx]
            styled = style(raw, active_palette) if style is not None else raw
            pad = " " * (width - len(raw))
            if align == "right":
                parts.append(f"{pad}{styled}")
            elif idx == last_non_empty:
                parts.append(styled)
            else:
                parts.append(f"{styled}{pad}")
        return gap.join(parts)

    def _style_header(text: str, pal: Palette) -> str:
        return pal.title(text)

    header_styles: tuple[CellStyler, ...] = (_style_header,) * column_count
    separator = active_palette.dim(gap.join("-" * width for width in widths))
    lines = [_format_row(safe_headers, header_styles), separator]
    for row in safe_rows:
        lines.append(_format_row(row, resolved_styles))
    return "\n".join(lines)


class OutputManager:
    """Centralized stdout/stderr formatting honoring `--format`, `--json`, `--yaml`, `--color`."""

    def __init__(self, ctx: CommandContext) -> None:
        self._ctx = ctx
        stdout_tty = bool(getattr(sys.stdout, "isatty", lambda: False)())
        stderr_tty = bool(getattr(sys.stderr, "isatty", lambda: False)())
        self.stdout_palette = create_palette(
            ctx.color, is_tty=stdout_tty, output_format=ctx.output_format
        )
        self.stderr_palette = create_palette(
            ctx.color, is_tty=stderr_tty, output_format=ctx.output_format
        )

    @property
    def format(self) -> OutputFormat:
        return self._ctx.output_format

    @property
    def as_json(self) -> bool:
        return self._ctx.as_json

    @property
    def as_yaml(self) -> bool:
        return self._ctx.as_yaml

    @property
    def is_structured(self) -> bool:
        return self._ctx.is_structured

    def data(
        self,
        payload: Any,
        text_formatter: Callable[[], None] | None = None,
        *,
        sort_keys: bool = False,
        ensure_ascii: bool = False,
    ) -> None:
        """Emit JSON or YAML to stdout when structured, else invoke *text_formatter*."""
        if self._ctx.output_format == "json":
            self.json_data(payload, sort_keys=sort_keys, ensure_ascii=ensure_ascii)
        elif self._ctx.output_format == "yaml":
            self.yaml_data(payload, sort_keys=sort_keys)
        elif text_formatter is not None:
            text_formatter()

    def json_data(
        self,
        payload: Any,
        *,
        sort_keys: bool = False,
        ensure_ascii: bool = False,
        err: bool = False,
    ) -> None:
        """Emit one formatted JSON document (always ANSI-free)."""
        typer.echo(
            format_json(payload, sort_keys=sort_keys, ensure_ascii=ensure_ascii),
            err=err,
            color=False,
        )

    def yaml_data(self, payload: Any, *, sort_keys: bool = False, err: bool = False) -> None:
        """Emit one formatted YAML document (always ANSI-free)."""
        typer.echo(format_yaml(payload, sort_keys=sort_keys), err=err, color=False)

    def structured_data(
        self,
        payload: Any,
        *,
        sort_keys: bool = False,
        ensure_ascii: bool = False,
        err: bool = False,
    ) -> None:
        """Emit *payload* using the active structured format (`json` or `yaml`)."""
        fmt = self._ctx.output_format
        if fmt == "text":
            raise ValueError("structured_data requires json or yaml format")
        typer.echo(
            format_structured(payload, fmt, sort_keys=sort_keys, ensure_ascii=ensure_ascii),
            err=err,
            color=False,
        )

    def table(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[str]],
        *,
        alignments: Sequence[ColumnAlign] | None = None,
        cell_styles: Sequence[CellStyler | None] | None = None,
        column_gap: int = 2,
    ) -> None:
        """Emit an aligned, semantically styled table to stdout."""
        self.text(
            render_table(
                headers,
                rows,
                palette=self.stdout_palette,
                alignments=alignments,
                cell_styles=cell_styles,
                column_gap=column_gap,
            )
        )

    def text(self, message: str = "", *, nl: bool = True) -> None:
        """Write human-readable primary output to stdout."""
        typer.echo(message, nl=nl, color=self.stdout_palette.enabled)

    def warn(self, message: str) -> None:
        """Write a plain warning diagnostic to stderr (never JSON, preserving `json-framing`)."""
        typer.echo(
            f"{self.stderr_palette.warn('Warning:')} {message}",
            err=True,
            color=self.stderr_palette.enabled,
        )

    def error(self, message: str) -> None:
        """Write a plain error diagnostic to stderr (never JSON, preserving `json-framing`)."""
        typer.echo(
            f"{self.stderr_palette.error('Error:')} {message}",
            err=True,
            color=self.stderr_palette.enabled,
        )


def emit_error(
    message: str,
    *,
    structured: bool = False,
    output_format: OutputFormat | None = None,
    color: ColorChoice = "auto",
) -> None:
    """Emit a top-level plain CLI error on stderr when no :class:`OutputManager` exists yet."""
    stderr_tty = bool(getattr(sys.stderr, "isatty", lambda: False)())
    palette = create_palette(
        color,
        is_tty=stderr_tty,
        structured=structured,
        output_format=output_format,
    )
    typer.echo(f"{palette.error('Error:')} {message}", err=True, color=palette.enabled)
