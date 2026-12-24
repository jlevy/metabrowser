"""Typed command context, color policy, and storage-override scoping for `metab`."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal

import typer

type ColorChoice = Literal["auto", "always", "never"]
COLOR_CHOICES: Final[tuple[ColorChoice, ...]] = ("auto", "always", "never")
DEFAULT_COLOR: Final[ColorChoice] = "auto"


def parse_color_choice(value: str) -> ColorChoice:
    """Validate `--color` value against `auto`, `always`, `never`."""
    normalized = value.strip().lower()
    if normalized == "auto":
        return "auto"
    if normalized == "always":
        return "always"
    if normalized == "never":
        return "never"
    raise typer.BadParameter(
        f"{value!r} is not one of {', '.join(COLOR_CHOICES)}", param_hint="--color"
    )


def should_colorize(
    color: ColorChoice,
    *,
    is_tty: bool,
    as_json: bool = False,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Decide whether human-facing CLI output should include ANSI color codes.

    Precedence:
    1. `--json` always disables color (machine-readable output stays ANSI-free).
    2. Explicit `--color never` disables color; `--color always` forces color.
    3. Non-empty `NO_COLOR` disables automatic color (https://no-color.org/).
    4. `FORCE_COLOR` (set and not `"0"`) enables automatic color.
    5. Destination stream TTY detection (`is_tty`).
    """
    if as_json:
        return False
    if color == "never":
        return False
    if color == "always":
        return True
    env = os.environ if environ is None else environ
    if env.get("NO_COLOR"):
        return False
    force = env.get("FORCE_COLOR")
    if force and force != "0":
        return True
    return is_tty


# Options that consume the immediately following argv token as a value, so a
# value like ``--ref --json`` or ``--color never`` is not misread during pre-scan.
_VALUE_TAKING_OPTIONS: Final[frozenset[str]] = frozenset(
    {
        "-C",
        "--root",
        "--path",
        "--port",
        "--host",
        "--ref",
        "--checkout",
        "--plugins-dir",
        "--data",
        "--format",
        "--index-timeout",
        "--detail",
        "--max-depth",
        "--max-files",
        "--type",
        "--age",
        "--min-size",
        "--patch",
        "--open-in",
        "--app-bundle-id",
        "--ssh-options",
        "--zone",
        "--project",
        "--older-than",
        "--source",
        "--store",
        "--limit",
        "--color",
        "--cache-dir",
        "--config-dir",
        "--log-level",
    }
)


def color_option_from_argv(argv: list[str] | None = None) -> ColorChoice:
    """Pre-scan raw argv for `--color` (last-wins) so help/usage output respects it early."""
    args = sys.argv[1:] if argv is None else argv
    chosen: ColorChoice = DEFAULT_COLOR
    index = 0
    while index < len(args):
        token = args[index]
        if token == "--":
            break
        if token.startswith("--color="):
            raw = token.split("=", 1)[1].strip().lower()
            if raw in COLOR_CHOICES:
                chosen = raw  # type: ignore[assignment]
            index += 1
            continue
        if token == "--color" and index + 1 < len(args):
            raw = args[index + 1].strip().lower()
            if raw in COLOR_CHOICES:
                chosen = raw  # type: ignore[assignment]
            index += 2
            continue
        if token in _VALUE_TAKING_OPTIONS:
            index += 2
            continue
        index += 1
    return chosen


def json_flag_in_argv(argv: list[str] | None = None) -> bool:
    """Pre-scan raw argv for `--json` so early help color decisions respect it."""
    args = sys.argv[1:] if argv is None else argv
    index = 0
    while index < len(args):
        token = args[index]
        if token == "--":
            break
        if token == "--json":
            return True
        if token in _VALUE_TAKING_OPTIONS:
            index += 2
            continue
        index += 1
    return False


@dataclass
class CommandContext:
    """Mutable per-invocation context shared across root group and subcommands."""

    as_json: bool = False
    color: ColorChoice = DEFAULT_COLOR
    cache_dir: Path | None = None
    config_dir: Path | None = None
    log_level: str = ""
    explicit_config_dir: bool = False
    _storage_applied: bool = False

    def merge(
        self,
        *,
        as_json: bool = False,
        color: ColorChoice | None = None,
        cache_dir: Path | None = None,
        config_dir: Path | None = None,
        log_level: str = "",
    ) -> None:
        if as_json:
            self.as_json = True
        if color is not None:
            self.color = color
        if cache_dir is not None:
            self.cache_dir = cache_dir
        if config_dir is not None:
            self.config_dir = config_dir
            self.explicit_config_dir = True
        if log_level:
            self.log_level = log_level

    def apply_storage_overrides(self, ctx: typer.Context) -> None:
        """Apply `--cache-dir` / `--config-dir` to os.environ for the command's lifetime."""
        if self._storage_applied:
            return
        self._storage_applied = True
        for variable, directory in (
            ("METABROWSER_CACHE_DIR", self.cache_dir),
            ("METABROWSER_CONFIG_DIR", self.config_dir),
        ):
            if directory is None:
                continue
            previous = os.environ.get(variable)

            def restore(name: str = variable, value: str | None = previous) -> None:
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

            ctx.call_on_close(restore)
            os.environ[variable] = str(directory.absolute())


def get_command_context(ctx: Any) -> CommandContext:
    """Return the shared :class:`CommandContext` attached to the root Click context."""
    root = ctx.find_root()
    if isinstance(root.obj, CommandContext):
        return root.obj
    context = CommandContext()
    root.obj = context
    return context
