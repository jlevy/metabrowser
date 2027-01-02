"""``fdu`` capability probe and status adapter over :mod:`metabrowser.external_tools`.

Discovery, version floor evaluation, stat-signature caching, and package-manager remedies
are declared once in ``manifest.toml`` under ``[[external_tool]]`` and owned by
:class:`~metabrowser.external_tools.ExternalToolRegistry`. This module supplies only the
``fdu``-specific graph capability probe (:func:`probe_fdu_capabilities`) and the
:class:`FduStatus` projection consumed by ``code-analysis`` routes and tests.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Final, Literal

from metabrowser.event_log_semantics import RowSemantics, format_full_command
from metabrowser.external_tools import (
    TOOL_STATUS_TTL_S,
    TOOL_VERSION_MAX_BYTES,
    TOOL_VERSION_TIMEOUT_S,
    ToolStatus,
    external_tool_registry,
    parse_tool_version,
    tool_install_remedy,
    tool_upgrade_remedy,
)
from metabrowser.plugin_api import PluginAvailability, Remedy
from metabrowser.plugin_loader.manifest import ExternalToolSpec, load_manifest
from metabrowser.plugin_subprocess import tool_environment

# The Code Analysis plugin is in progress and disabled by default while the upcoming
# code-analysis stack stabilizes its views and backend contracts. Flip this constant to
# ``True`` to re-enable plugin discovery, routes, static assets, and the folder Code tab.
CODE_ANALYSIS_ENABLED: Final[bool] = False
_DOCTOR_CHECK_TITLE: Final = "fdu (Code Analysis)"

# First fdu release shipping `fdu.report/14` per-row metrics (`--analyze=metrics`,
# `--type-mix`) and `fdu.graph/1` (`--extract=graph --format=jsonl`).
FDU_MINIMUM: Final[tuple[int, int, int]] = (0, 8, 0)
FDU_MINIMUM_LABEL: Final = ".".join(str(part) for part in FDU_MINIMUM)

# Measured 2026-12-29 with fdu 0.8.1 on macOS: `fdu --version` took <15 ms and the
# empty-dir capability probe took <15 ms. Five seconds bounds a hung binary without
# failing under heavy machine load.
FDU_VERSION_TIMEOUT_S: Final[float] = TOOL_VERSION_TIMEOUT_S
FDU_CAPABILITY_TIMEOUT_S: Final[float] = 5.0
FDU_VERSION_MAX_BYTES: Final[int] = TOOL_VERSION_MAX_BYTES
FDU_STATUS_TTL_S: Final[float] = TOOL_STATUS_TTL_S

INSTALL_PAGE: Final = "https://github.com/jlevy/fdu"
INSTALL_COMMAND: Final = "uv tool install --no-build fdu"
FDU_UPGRADE_COMMANDS: Final[dict[str, str]] = {
    "homebrew": "brew upgrade fdu",
    "macports": "sudo port upgrade fdu",
    "cargo": "cargo install --locked fdu",
    "uv_tool": "uv tool upgrade fdu",
}

type FduStatusState = Literal["ok", "fdu_missing", "fdu_too_old", "fdu_failed"]

_TOOL_TO_FDU_STATE: Final[Mapping[str, FduStatusState]] = {
    "ok": "ok",
    "missing": "fdu_missing",
    "too_old": "fdu_too_old",
    "failed": "fdu_failed",
}

_SAFE_HEADLINE_TOKEN_RE: Final = re.compile(r"^[A-Za-z0-9_@%+=:,./?&~-]+$")

_FDU_VALUED_OPTIONS: Final[frozenset[str]] = frozenset(
    {
        "--view",
        "--extract",
        "--analyze",
        "--ignored",
        "--format",
        "--graph-lang",
        "--depth",
        "--scan-depth",
        "--limit",
        "--type-mix",
        "--words-per-page",
        "--cache",
        "--cache-dir",
        "--size",
        "--time",
        "--kind",
        "--sort",
        "--exclude",
    }
)
_FDU_BOILERPLATE_FORMATS: Final[frozenset[str]] = frozenset({"json", "jsonl"})
_FDU_BOILERPLATE_BOOL_FLAGS: Final[frozenset[str]] = frozenset({"--allow-partial", "--quiet"})

_FDU_LANGUAGE_LABELS: Final[Mapping[str, str]] = {
    "py": "Python",
    "python": "Python",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "jsx": "JSX",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "tsx": "TSX",
    "rs": "Rust",
    "rust": "Rust",
    "lean": "Lean",
    "lean4": "Lean",
}

_FDU_SORT_LABELS: Final[Mapping[str, str]] = {
    "code_lines": "source lines",
    "physical_lines": "lines",
    "lines": "lines",
    "bytes": "size",
    "size": "size",
    "allocated": "disk usage",
    "age": "age",
    "time": "modification time",
    "modified": "modification time",
    "changed": "change time",
    "document_words": "word count",
    "words": "word count",
    "path": "path",
    "name": "name",
}

_FDU_SINGLE_VIEW_SUMMARIES: Final[Mapping[str, str]] = {
    "summary": "Summarize folder disk usage",
    "tree": "Inspect folder tree",
    "code": "Analyze code metrics",
    "documents": "Analyze document metrics",
    "languages": "Analyze language breakdown",
    "families": "Analyze file families",
    "types": "Analyze file types",
    "extensions": "Analyze file extensions",
    "ages": "Analyze file ages",
    "largest": "List largest files",
    "recent": "List recently changed files",
}


@cache
def _fdu_tool_spec() -> ExternalToolSpec:
    manifest = load_manifest(Path(__file__).with_name("manifest.toml"))
    for spec in manifest.external_tools:
        if spec.id == "fdu":
            return spec
    raise RuntimeError("code-analysis manifest.toml is missing [[external_tool]] id='fdu'")


def _ensure_fdu_registered() -> ExternalToolSpec:
    spec = _fdu_tool_spec()
    registry = external_tool_registry()
    if registry.get_spec("fdu") is None:
        registry.register_spec("code-analysis", spec, plugin_display_name="Code Analysis")
    return spec


def fdu_executable() -> str | None:
    """Absolute path of ``fdu`` on ``PATH``, or ``None``. Looked up on every call."""
    found = shutil.which("fdu")
    return os.path.abspath(found) if found else None


def parse_fdu_version(raw: str) -> str | None:
    """Extract the version token from ``fdu --version`` output (e.g. ``fdu 0.8.1``)."""
    return parse_tool_version(raw)


def fdu_upgrade_remedy(path: str) -> Remedy:
    """Return the package-manager-aware upgrade remedy for an ``fdu`` below minimum."""
    return tool_upgrade_remedy(_fdu_tool_spec(), path, target_name="Code Analysis")


def fdu_install_remedy() -> Remedy:
    """Return the installation remedy when ``fdu`` is not found on ``PATH``."""
    remedy = tool_install_remedy(_fdu_tool_spec())
    assert remedy is not None
    return remedy


def probe_fdu_capabilities(path: str) -> dict[str, object]:
    """Lazily probe ``fdu`` graph capability flags (never run during server import)."""
    supported = False
    with tempfile.TemporaryDirectory(prefix="metab-fdu-probe-") as probe_dir:
        try:
            completed = subprocess.run(
                [
                    path,
                    "--extract=graph",
                    "--ignored=exclude",
                    "--format=jsonl",
                    "--scan-depth=0",
                    probe_dir,
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=FDU_CAPABILITY_TIMEOUT_S,
                check=False,
                env=tool_environment(),
            )
            supported = completed.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            supported = False
    return {
        "graph_supported": True,
        "graph_ignored_flag_supported": supported,
    }


@dataclass(frozen=True, slots=True)
class FduStatus:
    """Structured availability and capability status for ``fdu``."""

    state: FduStatusState
    message: str
    fdu_path: str | None = None
    fdu_version: str | None = None
    graph_supported: bool = False
    graph_ignored_flag_supported: bool = False
    remedy: Remedy | None = None
    _tool_status: ToolStatus | None = None

    @property
    def enabled(self) -> bool:
        return self.state == "ok"

    def to_json(self) -> dict[str, object]:
        return {
            "state": self.state,
            "message": self.message,
            "fdu_path": self.fdu_path,
            "fdu_version": self.fdu_version,
            "fdu_minimum": FDU_MINIMUM_LABEL,
            "graph_supported": self.graph_supported,
            "graph_ignored_flag_supported": self.graph_ignored_flag_supported,
            "remedy": self.remedy.to_json() if self.remedy is not None else None,
        }

    def to_availability(self) -> PluginAvailability:
        """Convert into the declarative :class:`PluginAvailability` used by discovery and doctor."""
        if self._tool_status is not None:
            return self._tool_status.to_availability()
        spec = _fdu_tool_spec()
        tool_state: Literal["ok", "missing", "too_old", "failed"] = (
            "ok"
            if self.state == "ok"
            else "missing"
            if self.state == "fdu_missing"
            else "too_old"
            if self.state == "fdu_too_old"
            else "failed"
        )
        return ToolStatus(
            id=spec.id,
            binary=spec.binary,
            display_name=spec.display_name,
            state=tool_state,
            enabled=self.enabled,
            path=self.fdu_path,
            version=self.fdu_version,
            min_version=spec.min_version,
            meter_channel=spec.meter_channel,
            missing_state=spec.missing_state,
            message=self.message,
            remedy=self.remedy,
            capabilities={
                "graph_supported": self.graph_supported,
                "graph_ignored_flag_supported": self.graph_ignored_flag_supported,
            },
            plugins=("code-analysis",),
            unaffected=spec.unaffected,
        ).to_availability()


def _from_tool_status(status: ToolStatus) -> FduStatus:
    return FduStatus(
        state=_TOOL_TO_FDU_STATE[status.state],
        message=status.message,
        fdu_path=status.path,
        fdu_version=status.version,
        graph_supported=bool(status.capabilities.get("graph_supported", status.state == "ok")),
        graph_ignored_flag_supported=bool(
            status.capabilities.get("graph_ignored_flag_supported", False)
        ),
        remedy=status.remedy,
        _tool_status=status,
    )


def forget_fdu_status() -> None:
    """Clear all kept ``fdu`` status and capability probes."""
    external_tool_registry().forget("fdu")


async def fdu_status(*, fresh: bool = False) -> FduStatus:
    """Probe ``fdu`` status asynchronously via :class:`ExternalToolRegistry`."""
    _ensure_fdu_registered()
    if fresh:
        forget_fdu_status()
    status = await external_tool_registry().probe_tool(
        "fdu", fresh=fresh, include_capabilities=True
    )
    return _from_tool_status(status)


def fdu_status_sync() -> FduStatus:
    """Bounded synchronous version check via :class:`ExternalToolRegistry`."""
    _ensure_fdu_registered()
    status = external_tool_registry().probe_sync("fdu", include_capabilities=False)
    return _from_tool_status(status)


def _headline_token(token: str) -> str:
    if not token:
        return "''"
    if _SAFE_HEADLINE_TOKEN_RE.fullmatch(token):
        return token
    return shlex.quote(token)


def _parse_int_or_raw(value: str) -> int | str:
    try:
        return int(value)
    except ValueError:
        return value


def _extend_unique(dest: list[str], raw_csv: str) -> None:
    for part in raw_csv.split(","):
        token = part.strip()
        if token and token not in dest:
            dest.append(token)


def _format_language_list(languages: Sequence[str]) -> str:
    labels: list[str] = []
    seen: set[str] = set()
    for raw in languages:
        key = raw.strip().lower()
        if not key:
            continue
        label = _FDU_LANGUAGE_LABELS.get(key, raw.strip().capitalize())
        if label not in seen:
            seen.add(label)
            labels.append(label)
    if not labels:
        return ""
    if len(labels) == 1:
        return labels[0]
    if len(labels) == 2:
        return f"{labels[0]} & {labels[1]}"
    return f"{', '.join(labels[:-1])} & {labels[-1]}"


def _summarize_fdu(
    *,
    extract: str | None,
    views: Sequence[str],
    analyze: str | None,
    languages: Sequence[str],
    sort_by: str | None,
    flags: Sequence[str],
    operands: Sequence[str],
) -> str:
    flag_set = set(flags)
    if "--version" in flag_set or "-V" in flag_set:
        return "Check fdu version"
    if "--capabilities" in flag_set:
        return "Check fdu capabilities"
    if extract:
        if extract == "graph":
            lang_phrase = _format_language_list(languages)
            if lang_phrase:
                return f"Extract {lang_phrase} code graph"
            return "Extract code graph"
        return f"Extract {extract}"
    if views == ["files"]:
        if sort_by:
            sort_label = _FDU_SORT_LABELS.get(sort_by, sort_by.replace("_", " "))
            return f"List files by {sort_label}"
        if analyze in {"code", "metrics"}:
            return "List files with code metrics"
        return "List files"
    if analyze:
        if analyze in {"metrics", "code"}:
            if views == ["documents"]:
                return "Analyze document metrics"
            return "Analyze code metrics"
        if analyze in {"words", "documents"}:
            return "Analyze document metrics"
        return f"Analyze {analyze}"
    if len(views) == 1:
        single = _FDU_SINGLE_VIEW_SUMMARIES.get(views[0])
        if single is not None:
            return single
        return f"Inspect fdu {views[0]} view"
    if len(views) > 1:
        return "Inspect folder metrics"
    if operands:
        return "Inspect folder with fdu"
    return "Run fdu"


def describe_fdu_command(program: str, args: Sequence[str]) -> RowSemantics:
    """Parse an ``fdu`` CLI invocation into Event Log :class:`RowSemantics`."""
    prog = program.strip() or "fdu"
    clean_args = [arg for arg in args if arg != "…"]
    command = format_full_command(prog, clean_args) if clean_args else prog

    extract: str | None = None
    views: list[str] = []
    analyze: str | None = None
    languages: list[str] = []
    ignored: str | None = None
    fmt: str | None = None
    depth: int | str | None = None
    scan_depth: int | str | None = None
    limit: int | str | None = None
    cache_mode: str | None = None
    cache_dir: str | None = None
    size_mode: str | None = None
    time_mode: str | None = None
    kind: str | None = None
    sort_by: str | None = None
    operands: list[str] = []
    flags: list[str] = []
    cli_tokens: list[str] = [_headline_token(prog)]

    after_dashdash = False
    idx = 0
    while idx < len(clean_args):
        raw = clean_args[idx]
        if after_dashdash:
            operands.append(raw)
            cli_tokens.append(_headline_token(raw))
            idx += 1
            continue
        if raw == "--":
            after_dashdash = True
            cli_tokens.append("--")
            idx += 1
            continue

        if raw.startswith("--"):
            if "=" in raw:
                opt, _, inline_val = raw.partition("=")
                has_inline = True
            else:
                opt, inline_val, has_inline = raw, None, False

            if opt in _FDU_VALUED_OPTIONS:
                if has_inline:
                    assert inline_val is not None
                    val = inline_val
                    consumed: tuple[str, ...] = (raw,)
                    idx += 1
                elif idx + 1 < len(clean_args):
                    val = clean_args[idx + 1]
                    consumed = (opt, val)
                    idx += 2
                else:
                    val = ""
                    consumed = (opt,)
                    idx += 1

                omit_from_cli = False
                if opt == "--view":
                    _extend_unique(views, val)
                elif opt == "--extract":
                    extract = val
                elif opt == "--analyze":
                    analyze = val
                elif opt == "--graph-lang":
                    _extend_unique(languages, val)
                elif opt == "--ignored":
                    ignored = val
                elif opt == "--format":
                    fmt = val
                    if val in _FDU_BOILERPLATE_FORMATS:
                        omit_from_cli = True
                elif opt == "--depth":
                    if val:
                        depth = _parse_int_or_raw(val)
                elif opt == "--scan-depth":
                    if val:
                        scan_depth = _parse_int_or_raw(val)
                elif opt == "--limit":
                    if val:
                        limit = _parse_int_or_raw(val)
                elif opt == "--cache":
                    cache_mode = val
                    if val == "auto":
                        omit_from_cli = True
                elif opt == "--cache-dir":
                    cache_dir = val
                    omit_from_cli = True
                elif opt == "--size":
                    size_mode = val
                elif opt == "--time":
                    time_mode = val
                elif opt == "--kind":
                    kind = val
                elif opt == "--sort":
                    sort_by = val
                else:
                    flags.extend(consumed)

                if not omit_from_cli:
                    cli_tokens.extend(_headline_token(tok) for tok in consumed)
                continue

            flags.append(raw)
            if opt not in _FDU_BOILERPLATE_BOOL_FLAGS or has_inline:
                cli_tokens.append(_headline_token(raw))
            idx += 1
            continue

        if raw.startswith("-") and raw != "-":
            flags.append(raw)
            cli_tokens.append(_headline_token(raw))
            idx += 1
            continue

        operands.append(raw)
        cli_tokens.append(_headline_token(raw))
        idx += 1

    params: dict[str, Any] = {}
    if extract:
        params["extract"] = extract
    if views:
        params["views"] = views
    if analyze:
        params["analyze"] = analyze
    if languages:
        params["languages"] = languages
    if ignored:
        params["ignored"] = ignored
    if fmt:
        params["format"] = fmt
    if depth is not None:
        params["depth"] = depth
    if scan_depth is not None:
        params["scan_depth"] = scan_depth
    if limit is not None:
        params["limit"] = limit
    if size_mode:
        params["size"] = size_mode
    if time_mode:
        params["time"] = time_mode
    if kind:
        params["kind"] = kind
    if sort_by:
        params["sort"] = sort_by
    if cache_mode:
        params["cache"] = cache_mode
    if cache_dir:
        params["cache_dir"] = cache_dir
    if operands:
        params["operands"] = operands
    if flags:
        params["flags"] = flags

    summary = _summarize_fdu(
        extract=extract,
        views=views,
        analyze=analyze,
        languages=languages,
        sort_by=sort_by,
        flags=flags,
        operands=operands,
    )
    return RowSemantics(
        cli=" ".join(cli_tokens),
        command=command,
        summary=summary,
        params=params or None,
    )


def plugin_availability() -> PluginAvailability:
    """Declarative ``[plugin] availability`` entry point for ``code-analysis``."""
    if not CODE_ANALYSIS_ENABLED:
        return PluginAvailability(
            enabled=False,
            doctor_state="info",
            summary="Disabled while in progress",
            check_id="fdu",
            check_title=_DOCTOR_CHECK_TITLE,
        )
    return fdu_status_sync().to_availability()


__all__ = [
    "CODE_ANALYSIS_ENABLED",
    "FDU_CAPABILITY_TIMEOUT_S",
    "FDU_MINIMUM",
    "FDU_MINIMUM_LABEL",
    "FDU_STATUS_TTL_S",
    "FDU_UPGRADE_COMMANDS",
    "FDU_VERSION_MAX_BYTES",
    "FDU_VERSION_TIMEOUT_S",
    "INSTALL_COMMAND",
    "INSTALL_PAGE",
    "FduStatus",
    "FduStatusState",
    "describe_fdu_command",
    "fdu_executable",
    "fdu_install_remedy",
    "fdu_status",
    "fdu_status_sync",
    "fdu_upgrade_remedy",
    "forget_fdu_status",
    "parse_fdu_version",
    "plugin_availability",
    "probe_fdu_capabilities",
]
