"""Typed command context, output-format/color policy, and storage-override scoping for `metab`."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal

import typer

type ColorChoice = Literal["auto", "always", "never"]
COLOR_CHOICES: Final[tuple[ColorChoice, ...]] = ("auto", "always", "never")
DEFAULT_COLOR: Final[ColorChoice] = "auto"

type OutputFormat = Literal["text", "json", "yaml"]
type StructuredFormat = Literal["json", "yaml"]
OUTPUT_FORMATS: Final[tuple[OutputFormat, ...]] = ("text", "json", "yaml")
DEFAULT_FORMAT: Final[OutputFormat] = "text"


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


def parse_output_format(value: str) -> OutputFormat:
    """Validate `--format` value against `text`, `json`, `yaml`."""
    normalized = value.strip().lower()
    if normalized == "text":
        return "text"
    if normalized == "json":
        return "json"
    if normalized == "yaml":
        return "yaml"
    raise typer.BadParameter(
        f"{value!r} is not one of {', '.join(OUTPUT_FORMATS)}", param_hint="--format"
    )


def should_colorize(
    color: ColorChoice,
    *,
    is_tty: bool,
    structured: bool = False,
    output_format: OutputFormat | None = None,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Decide whether human-facing CLI output should include ANSI color codes.

    Precedence:
    1. Structured formats (`json`, `yaml`) always disable color (machine-readable output
       stays ANSI-free).
    2. Explicit `--color never` disables color; `--color always` forces color.
    3. Non-empty `NO_COLOR` disables automatic color (https://no-color.org/).
    4. `FORCE_COLOR` (set and not `"0"`) enables automatic color.
    5. Destination stream TTY detection (`is_tty`).
    """
    if structured or (output_format is not None and output_format != "text"):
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


def structured_format_in_argv(argv: list[str] | None = None) -> bool:
    """Pre-scan raw argv for structured output flags (`--json`, `--yaml`, `--format json|yaml`).

    Scans the full argv so `--format` obeys last-wins during early `--help` color
    decisions (matching `color_option_from_argv`) while keeping `--json`/`--yaml` sticky.
    """
    args = sys.argv[1:] if argv is None else argv
    shorthand_structured = False
    last_format: str | None = None
    index = 0
    while index < len(args):
        token = args[index]
        if token == "--":
            break
        if token in ("--json", "--yaml"):
            shorthand_structured = True
            index += 1
            continue
        if token.startswith("--format="):
            raw = token.split("=", 1)[1].strip().lower()
            if raw in OUTPUT_FORMATS:
                last_format = raw
            index += 1
            continue
        if token == "--format" and index + 1 < len(args):
            raw = args[index + 1].strip().lower()
            if raw in OUTPUT_FORMATS:
                last_format = raw
            index += 2
            continue
        if token in _VALUE_TAKING_OPTIONS:
            index += 2
            continue
        index += 1
    return shorthand_structured or last_format in ("json", "yaml")


@dataclass
class CommandContext:
    """Mutable per-invocation context shared across root group and subcommands."""

    output_format: OutputFormat = DEFAULT_FORMAT
    explicit_formats: list[tuple[str, OutputFormat]] = field(default_factory=list)
    color: ColorChoice = DEFAULT_COLOR
    cache_dir: Path | None = None
    config_dir: Path | None = None
    log_level: str = ""
    offline: bool = False
    explicit_config_dir: bool = False
    _storage_applied: bool = False
    _offline_applied: bool = False

    @property
    def as_json(self) -> bool:
        return self.output_format == "json"

    @property
    def as_yaml(self) -> bool:
        return self.output_format == "yaml"

    @property
    def is_structured(self) -> bool:
        return self.output_format != "text"

    def has_explicit_format(self) -> bool:
        return bool(self.explicit_formats)

    def format_flag_label(self) -> str:
        """Name the format option the user passed, for accurate error messages."""
        if self.explicit_formats:
            return self.explicit_formats[0][0]
        return f"--format {self.output_format}"

    def resolve_output_format(self, ctx: typer.Context) -> OutputFormat:
        """Validate and finalize `--format`, `--json`, and `--yaml` combinations."""
        if not self.explicit_formats:
            self.output_format = DEFAULT_FORMAT
            return self.output_format
        first_flag, first_fmt = self.explicit_formats[0]
        for flag, fmt in self.explicit_formats[1:]:
            if fmt != first_fmt:
                if {first_flag, flag} == {"--json", "--yaml"}:
                    ctx.fail("--json and --yaml are mutually exclusive")
                ctx.fail(f"{first_flag} conflicts with {flag}")
        self.output_format = first_fmt
        return self.output_format

    def merge(
        self,
        *,
        output_format: OutputFormat | None = None,
        as_json: bool = False,
        as_yaml: bool = False,
        color: ColorChoice | None = None,
        cache_dir: Path | None = None,
        config_dir: Path | None = None,
        log_level: str = "",
        offline: bool = False,
    ) -> None:
        if output_format is not None:
            self.explicit_formats.append((f"--format {output_format}", output_format))
            self.output_format = output_format
        if as_json:
            self.explicit_formats.append(("--json", "json"))
            self.output_format = "json"
        if as_yaml:
            self.explicit_formats.append(("--yaml", "yaml"))
            self.output_format = "yaml"
        if color is not None:
            self.color = color
        if cache_dir is not None:
            self.cache_dir = cache_dir
        if config_dir is not None:
            self.config_dir = config_dir
            self.explicit_config_dir = True
        if log_level:
            self.log_level = log_level
        if offline:
            self.offline = True

    def apply_offline_override(self, ctx: typer.Context) -> None:
        """Apply ``--offline`` / ``METABROWSER_OFFLINE`` via env and ConnectivityCoordinator."""
        if self._offline_applied:
            return
        self._offline_applied = True
        env_offline = os.environ.get("METABROWSER_OFFLINE", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        if not self.offline and not env_offline:
            return
        from metabrowser.connectivity import (
            OFFLINE_ENV,
            ConnectivityCoordinator,
            bind_connectivity,
            is_offline_env,
        )

        if self.offline:
            previous = os.environ.get(OFFLINE_ENV)

            def restore(value: str | None = previous) -> None:
                if value is None:
                    os.environ.pop(OFFLINE_ENV, None)
                else:
                    os.environ[OFFLINE_ENV] = value

            ctx.call_on_close(restore)
            os.environ[OFFLINE_ENV] = "1"
        if self.offline or is_offline_env():
            ctx.with_resource(bind_connectivity(ConnectivityCoordinator(manual_offline=True)))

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
