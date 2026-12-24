"""Unified target classification and resolution shared by all `metab` subcommands.

Preserves the lazy-import invariant: ordinary local browsing never imports
``metabrowser.cache.urls`` or ``metabrowser.cache.providers``.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING

import typer

from metabrowser.errors import CLIError

if TYPE_CHECKING:
    from metabrowser.cache.urls import GitSource

# Scheme followed by `//`, the one spelling that is always a source string regardless of
# what exists on disk. Matches `_SCHEME` in `cache/urls.py`.
EXPLICIT_URL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")

# Leading host without scheme (e.g. `github.com/owner/repo`), promoted to `https://` when
# a provider URL reducer claims it and nothing exists at that local path.
LEADING_HOST_RE = re.compile(r"^[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?=/|$)")


def is_plain_local_root(value: str) -> bool:
    """Return True when the grammar would classify *value* as a local path."""
    if value == "" or value.startswith("-"):
        return False
    if "://" in value or "::" in value:
        return False
    lowered = value.lower()
    if lowered.startswith(("https:", "ssh:", "file:", "http:", "git:")):
        return False
    at = value.find("@")
    return at <= 0 or "/" in value[:at] or ":" not in value[at + 1 :]


def names_existing_path(value: str) -> bool:
    """Return True when *value* should be treated as the existing local filesystem entry."""
    if value == "" or EXPLICIT_URL_RE.match(value) is not None:
        return False
    return os.path.lexists(value)


def root_in_full(value: str) -> str:
    """Return *value*, or `https://<value>` when it names no local path and a provider claims it."""
    if LEADING_HOST_RE.match(value) is None or os.path.lexists(value):
        return value
    from metabrowser.cache.providers import url_reducers

    in_full = f"https://{value}"
    if any(reducer.reduce(in_full) is not None for reducer in url_reducers()):
        return in_full
    return value


def local_root(ctx: typer.Context, value: str, *, param_name: str = "target") -> Path:
    """Return the local Path for *value*, refusing existing unreadable entries as usage errors."""
    try:
        os.stat(value)
    except (OSError, ValueError):
        return Path(value)
    if not os.access(value, os.R_OK):
        param = next((param for param in ctx.command.params if param.name == param_name), None)
        raise typer.BadParameter(f"Path {value!r} is not readable.", ctx=ctx, param=param)
    return Path(value)


def classify_target(
    ctx: typer.Context,
    target: str,
    *,
    param_name: str = "target",
) -> Path | GitSource:
    """Classify *target* into a local Path or a GitSource, raising CLIError on invalid sources."""
    expanded = root_in_full(target)
    if is_plain_local_root(expanded) or names_existing_path(expanded):
        return local_root(ctx, expanded, param_name=param_name)
    from metabrowser.cache.providers import url_reducers
    from metabrowser.cache.urls import LocalPath, RejectedRoot, classify_root_argument

    classified = classify_root_argument(expanded, reducers=url_reducers())
    if isinstance(classified, LocalPath):
        return local_root(ctx, classified.value, param_name=param_name)
    if isinstance(classified, RejectedRoot):
        detail = f": {classified.detail}" if classified.detail else ""
        raise CLIError(f"invalid target ({classified.reason}){detail}")
    return classified


def selection_as_git_source(
    value: str,
    *,
    local_base: Path | None = None,
    reject_invalid_explicit_url: bool = True,
) -> GitSource | None:
    """Return a ``GitSource`` when *value* is a Git/GitHub URL selection, else ``None``.

    Unlike :func:`classify_target`, non-URL strings (including local filenames with
    ``::`` or ``@`` inside an explicit ``-C`` root) return ``None`` rather than
    raising ``RejectedRoot`` errors.
    """
    is_explicit_url = EXPLICIT_URL_RE.match(value) is not None
    if not is_explicit_url:
        if local_base is not None:
            if os.path.lexists(local_base / value):
                return None
        elif names_existing_path(value):
            return None
        expanded = root_in_full(value)
        if is_plain_local_root(expanded):
            return None
    else:
        expanded = value

    from metabrowser.cache.providers import url_reducers
    from metabrowser.cache.urls import GitSource, RejectedRoot, classify_root_argument

    classified = classify_root_argument(expanded, reducers=url_reducers())
    if isinstance(classified, GitSource):
        return classified
    if isinstance(classified, RejectedRoot) and is_explicit_url and reject_invalid_explicit_url:
        detail = f": {classified.detail}" if classified.detail else ""
        raise CLIError(f"invalid target ({classified.reason}){detail}")
    return None


def require_local_target(
    ctx: typer.Context,
    target: str,
    *,
    command_label: str,
    param_name: str = "target",
) -> Path:
    """Require *target* to resolve to a local path; refuse Git sources with a clear remedy."""
    classified = classify_target(ctx, target, param_name=param_name)
    if isinstance(classified, Path):
        return classified
    if command_label == "walk":
        raise CLIError(
            f"`metab walk` runs the filesystem inventory walker, and a Git source has no "
            f"filesystem to walk ({classified.normalized}). Read a pinned tree with "
            "`metab api '/api/tree?depth=N' -C <url>`, or walk a local directory."
        )
    raise CLIError(
        f"{classified.transport} Git sources are not supported by `metab {command_label}` "
        f"({classified.normalized})."
    )


def refuse_checkout_on_folder(checkout: Path | None) -> None:
    if checkout is not None:
        raise CLIError(
            "--checkout names a checkout for a Git source to borrow objects from, and the "
            "target is a local path"
        )


def refuse_ref_on_source(ref: str | None) -> None:
    if ref is not None:
        raise CLIError(
            "--ref names a branch or tag of a local checkout, and the target is a Git source; "
            "name the branch or tag in the URL"
        )


def open_folder_on(ref: str | None) -> None:
    """Configure the local checkout revision view (`--ref`) before starting the app."""
    from metabrowser.checkout_revisions import open_on_ref

    open_on_ref(ref)


def resolve_target_or_event_log(
    ctx: typer.Context,
    target: str | None,
    *,
    event_log: bool,
    command_name: str,
) -> tuple[str, Path | None]:
    """Resolve either an explicit *target* or `--event-log`.

    Returns ``(target_string, event_log_dir_if_used)``.
    """
    if event_log:
        if target is not None:
            ctx.fail("--event-log names the folder to open; do not pass a target beside it")
        from metabrowser.cli.event_log_cli import event_log_directory

        log_dir = event_log_directory()
        return str(log_dir), log_dir
    if target is None:
        ctx.fail(
            f"Missing argument 'TARGET'. Pass a directory, file, or URL "
            f"(e.g. `metab {command_name} .`), or use `metab logs`."
        )
    return target, None
