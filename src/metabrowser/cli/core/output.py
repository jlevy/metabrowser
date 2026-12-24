"""Unified terminal output, semantic ANSI styling, JSON framing, and stream separation."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import typer

from metabrowser.cli.core.context import ColorChoice, CommandContext, should_colorize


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
) -> Palette:
    return Palette(enabled=should_colorize(color, is_tty=is_tty, as_json=as_json))


class OutputManager:
    """Centralized stdout/stderr formatting honoring `--json` and `--color`."""

    def __init__(self, ctx: CommandContext) -> None:
        self._ctx = ctx
        stdout_tty = bool(getattr(sys.stdout, "isatty", lambda: False)())
        stderr_tty = bool(getattr(sys.stderr, "isatty", lambda: False)())
        self.stdout_palette = create_palette(ctx.color, is_tty=stdout_tty, as_json=ctx.as_json)
        self.stderr_palette = create_palette(ctx.color, is_tty=stderr_tty, as_json=ctx.as_json)

    @property
    def as_json(self) -> bool:
        return self._ctx.as_json

    def data(self, payload: Any, text_formatter: Callable[[], None] | None = None) -> None:
        """Emit structured JSON to stdout when `--json` is active, else run *text_formatter*."""
        if self._ctx.as_json:
            self.json_data(payload)
        elif text_formatter is not None:
            text_formatter()

    def json_data(self, payload: Any, *, sort_keys: bool = False) -> None:
        """Emit one formatted JSON document on stdout."""
        typer.echo(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=sort_keys))

    def text(self, message: str = "", *, nl: bool = True) -> None:
        """Write human-readable primary output to stdout."""
        typer.echo(message, nl=nl)

    def warn(self, message: str) -> None:
        """Write a plain warning diagnostic to stderr (never JSON, preserving `json-framing`)."""
        typer.echo(f"{self.stderr_palette.warn('Warning:')} {message}", err=True)

    def error(self, message: str) -> None:
        """Write a plain error diagnostic to stderr (never JSON, preserving `json-framing`)."""
        typer.echo(f"{self.stderr_palette.error('Error:')} {message}", err=True)


def emit_error(message: str, *, as_json: bool = False, color: ColorChoice = "auto") -> None:
    """Emit a top-level plain CLI error on stderr when no :class:`OutputManager` exists yet."""
    stderr_tty = bool(getattr(sys.stderr, "isatty", lambda: False)())
    palette = create_palette(color, is_tty=stderr_tty, as_json=as_json)
    typer.echo(f"{palette.error('Error:')} {message}", err=True)
