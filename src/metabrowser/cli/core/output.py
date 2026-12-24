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
    should_colorize,
)

type ColumnAlign = Literal["left", "right"]
type CellStyler = Callable[[str, Palette], str]


def _ansi(code: str, text: str, *, enabled: bool) -> str:
    return f"\x1b[{code}m{text}\x1b[0m" if enabled else text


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
    as_json: bool = False,
    output_format: OutputFormat | None = None,
) -> Palette:
    return Palette(
        enabled=should_colorize(
            color,
            is_tty=is_tty,
            as_json=as_json,
            output_format=output_format,
        )
    )


def format_json(payload: Any, *, sort_keys: bool = False) -> str:
    """Serialize *payload* as a formatted JSON document string."""
    return json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=sort_keys)


def format_yaml(payload: Any, *, sort_keys: bool = False) -> str:
    """Serialize *payload* as a formatted YAML document string (lazy-imports PyYAML)."""
    import yaml

    return yaml.safe_dump(
        payload,
        sort_keys=sort_keys,
        default_flow_style=False,
        allow_unicode=True,
    ).rstrip("\n")


def format_structured(payload: Any, fmt: OutputFormat, *, sort_keys: bool = False) -> str:
    """Serialize *payload* in the requested structured format (`json` or `yaml`)."""
    if fmt == "yaml":
        return format_yaml(payload, sort_keys=sort_keys)
    return format_json(payload, sort_keys=sort_keys)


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

    Widths are computed strictly from raw (unstyled) cell strings so ANSI escape codes
    never shift column edges. Left-aligned final columns emit no trailing padding.
    """
    column_count = len(headers)
    if column_count == 0:
        return ""
    widths = [len(header) for header in headers]
    for row in rows:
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

    def _format_cell(
        raw: str,
        width: int,
        align: ColumnAlign,
        *,
        is_last: bool,
        style: CellStyler | None,
    ) -> str:
        styled = style(raw, active_palette) if style is not None else raw
        pad = " " * (width - len(raw))
        if align == "right":
            return f"{pad}{styled}"
        if is_last:
            return styled
        return f"{styled}{pad}"

    header_cells = [
        _format_cell(
            headers[idx],
            widths[idx],
            resolved_align[idx],
            is_last=idx == column_count - 1,
            style=lambda text, p: p.title(text),
        )
        for idx in range(column_count)
    ]
    separator = active_palette.dim(gap.join("-" * width for width in widths))
    lines = [gap.join(header_cells), separator]
    for row in rows:
        formatted = [
            _format_cell(
                row[idx],
                widths[idx],
                resolved_align[idx],
                is_last=idx == column_count - 1,
                style=resolved_styles[idx],
            )
            for idx in range(column_count)
        ]
        lines.append(gap.join(formatted))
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
    ) -> None:
        """Emit JSON or YAML to stdout when structured, else invoke *text_formatter*."""
        if self._ctx.output_format == "json":
            self.json_data(payload, sort_keys=sort_keys)
        elif self._ctx.output_format == "yaml":
            self.yaml_data(payload, sort_keys=sort_keys)
        elif text_formatter is not None:
            text_formatter()

    def json_data(self, payload: Any, *, sort_keys: bool = False, err: bool = False) -> None:
        """Emit one formatted JSON document."""
        typer.echo(format_json(payload, sort_keys=sort_keys), err=err)

    def yaml_data(self, payload: Any, *, sort_keys: bool = False, err: bool = False) -> None:
        """Emit one formatted YAML document."""
        typer.echo(format_yaml(payload, sort_keys=sort_keys), err=err)

    def structured_data(self, payload: Any, *, sort_keys: bool = False, err: bool = False) -> None:
        """Emit *payload* using the active structured format (`json` or `yaml`)."""
        typer.echo(
            format_structured(payload, self._ctx.output_format, sort_keys=sort_keys), err=err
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
        typer.echo(message, nl=nl)

    def warn(self, message: str) -> None:
        """Write a plain warning diagnostic to stderr (never JSON, preserving `json-framing`)."""
        typer.echo(f"{self.stderr_palette.warn('Warning:')} {message}", err=True)

    def error(self, message: str) -> None:
        """Write a plain error diagnostic to stderr (never JSON, preserving `json-framing`)."""
        typer.echo(f"{self.stderr_palette.error('Error:')} {message}", err=True)


def emit_error(
    message: str,
    *,
    as_json: bool = False,
    output_format: OutputFormat | None = None,
    color: ColorChoice = "auto",
) -> None:
    """Emit a top-level plain CLI error on stderr when no :class:`OutputManager` exists yet."""
    stderr_tty = bool(getattr(sys.stderr, "isatty", lambda: False)())
    palette = create_palette(
        color,
        is_tty=stderr_tty,
        as_json=as_json,
        output_format=output_format,
    )
    typer.echo(f"{palette.error('Error:')} {message}", err=True)
