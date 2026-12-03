"""The ``metab`` CLI: one flat command whose default operation is serving.

``metab .`` serves the current directory the way ``open .`` opens it on
macOS. Every other operation is a mode flag on the same command:

    metab path/to/directory            # browse a directory
    metab path/to/example.txt          # open file directly (root = parent)
    metab path/to/directory --path documents/report.pdf  # deep-link within root

    metab . --walk --format json       # inventory walk, no server
    metab . --check-api                # exercise navigation APIs, no browser
    metab file:///path/to/repo.git            # serve a Git source, pinned, untrusted
    metab file:///path/to/repo.git --no-serve  # acquire into the cache, no server
    metab https://github.com/owner/repo/blob/main/README.md --show README.md
    metab https://github.com/owner/repo/pull/1 --checkout ~/src/repo  # borrow, not clone
    metab --remote example-host --path /srv/shared-files  # SSH-tunnel a remote host
    metab ./notes --present            # open a folder, file, or GitHub URL in the app or a browser
    metab --plugins                    # what's discovered?
    metab --plugin example             # one plugin's manifest
    metab --doctor                     # diagnose this installation
    metab --help-topic index           # browse the installed manuals

Exactly one mode applies per invocation. Options that do not apply to
the selected mode are rejected with a usage error, using Click's
parameter-source tracking so defaults never trigger false rejections.
The canonical command is ``metab``; ``metabrowser`` is an alias.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn, TextIO, cast

import typer

from metabrowser import __version__
from metabrowser.build_version import display_version_line
from metabrowser.cli.common import PipeTrackingStream, silence_broken_pipe, validate_log_level
from metabrowser.cli.exit_codes import (
    PRESENT_BLOCKED_EXIT_CODE,
    PRESENT_NO_APP_EXIT_CODE,
    PRESENT_REFUSED_EXIT_CODE,
)
from metabrowser.cli.plugins import doctor_plugins, list_plugins, show_plugin
from metabrowser.cli.remote import run_remote
from metabrowser.cli.serve import run_serve
from metabrowser.cli.stdin_lifeline import stop_when_stdin_closes
from metabrowser.cli.walk_cli import (
    RECENCY_WINDOW_CHOICES,
    run_walk,
    validate_age,
    validate_detail,
    validate_format,
    validate_min_size,
)
from metabrowser.errors import CLIError
from metabrowser.open_in import OPEN_IN_CHOICES, OPEN_IN_ENV
from metabrowser.server_utils import MAX_TCP_PORT
from metabrowser.settings import DEFAULT_BROWSER_PORT

if TYPE_CHECKING:
    from metabrowser.cache.urls import GitSource

_PANEL_MODES = "Modes (default: serve ROOT)"
_PANEL_SHARED = "Shared by multiple modes (each option names its modes)"
_PANEL_SERVE = "Serve"
_PANEL_WALK = "Walk (--walk)"
_PANEL_DIFF = "Diff (--diff SPEC)"
_PANEL_API = "API (--api ROUTE)"
_PANEL_CHECK_API = "API check (--check-api)"
_PANEL_REMOTE = "Remote (--remote)"
_PANEL_PLUGINS = "Plugins (--plugins / --plugin / --doctor)"
_PANEL_PRESENT = "Present (--present)"
_PANEL_CACHE = "Repository cache (--cache-list / --cache-clean)"

# Which explicitly-passed options each mode accepts, keyed by Click
# parameter name. Options outside every set (ROOT, --version, the mode
# selectors) are never applicability-checked.
_MODE_OPTIONS: dict[str, frozenset[str]] = {
    "help-topic": frozenset(),
    "serve": frozenset(
        {
            "path",
            "port",
            "host",
            "no_open",
            "exit_on_eof",
            "plugins_dir",
            "log_level",
            "untrusted",
            "no_active_content",
            "allow_edits",
            "checkout",
            "ref",
            "open_event_log",
        }
    ),
    "walk": frozenset(
        {
            "fmt",
            "stream",
            "path",
            "open_event_log",
            "detail",
            "max_depth",
            "max_files",
            "log_level",
            "filter_type",
            "filter_age",
            "filter_min_size",
            "filter_ignored",
        }
    ),
    "diff": frozenset({"fmt", "diff_patch", "diff_check", "log_level"}),
    "api": frozenset(
        {
            "fmt",
            "data",
            "plugins_dir",
            "log_level",
            "index_timeout",
            "untrusted",
            "no_active_content",
            "allow_edits",
            "checkout",
            "ref",
            "open_event_log",
        }
    ),
    "show": frozenset(
        {
            "fmt",
            "plugins_dir",
            "log_level",
            "index_timeout",
            "untrusted",
            "no_active_content",
            "allow_edits",
            "checkout",
            "ref",
            "open_event_log",
        }
    ),
    "check-api": frozenset(
        {
            "plugins_dir",
            "log_level",
            "index_timeout",
            "untrusted",
            "no_active_content",
            "allow_edits",
            "checkout",
            "ref",
            "open_event_log",
        }
    ),
    "no-serve": frozenset({"log_level", "checkout"}),
    "remote": frozenset({"path", "base_port", "no_open", "ssh_options", "gcp", "zone", "project"}),
    "plugins": frozenset({"plugins_dir", "as_json"}),
    "plugin": frozenset({"plugins_dir", "as_json"}),
    "doctor": frozenset({"plugins_dir", "as_json"}),
    "present": frozenset({"path", "fmt", "dry_run", "app_bundle_id", "open_in"}),
    "settings": frozenset({"as_json", "set_setting", "reset_setting"}),
    "recent": frozenset({"as_json"}),
    "recent-add": frozenset(),
    "recent-forget": frozenset(),
    "recent-clear": frozenset(),
    "cache-list": frozenset({"fmt", "cache_age", "filter_min_size"}),
    "cache-clean": frozenset(
        {
            "fmt",
            "cache_age",
            "filter_min_size",
            "cache_sources",
            "cache_stores",
            "cache_all",
            "cache_apply",
            "cache_admit_legacy",
        }
    ),
}

_MODE_LABELS: dict[str, str] = {
    "help-topic": "--help-topic",
    "serve": "serve mode (the default)",
    "walk": "--walk",
    "diff": "--diff",
    "api": "--api",
    "show": "--show",
    "check-api": "--check-api",
    "no-serve": "--no-serve",
    "remote": "--remote",
    "plugins": "--plugins",
    "plugin": "--plugin",
    "doctor": "--doctor",
    "present": "--present",
    "settings": "--settings",
    "recent": "--recent",
    "recent-add": "--recent-add",
    "recent-forget": "--recent-forget",
    "recent-clear": "--recent-clear",
    "cache-list": "--cache-list",
    "cache-clean": "--cache-clean",
}

_OPTION_LABELS: dict[str, str] = {
    "set_setting": "--set",
    "reset_setting": "--reset",
    "path": "--path",
    "port": "--port",
    "host": "--host",
    "no_open": "--no-open",
    "exit_on_eof": "--exit-on-eof",
    "plugins_dir": "--plugins-dir",
    "log_level": "--log-level",
    "fmt": "--format",
    "diff_patch": "--diff-patch",
    "diff_check": "--diff-check",
    "stream": "--stream/--all-at-once",
    "detail": "--detail",
    "max_depth": "--max-depth",
    "max_files": "--max-files",
    "filter_type": "--type",
    "filter_age": "--age",
    "filter_min_size": "--min-size",
    "filter_ignored": "--ignored/--no-ignored",
    "data": "--data",
    "index_timeout": "--index-timeout",
    "base_port": "--base-port",
    "ssh_options": "--ssh-options",
    "gcp": "--gcp",
    "zone": "--zone",
    "project": "--project",
    "as_json": "--json",
    "untrusted": "--untrusted",
    "no_active_content": "--no-active-content",
    "allow_edits": "--allow-edits",
    "checkout": "--checkout",
    "ref": "--ref",
    "dry_run": "--dry-run",
    "app_bundle_id": "--app-bundle-id",
    "open_in": "--open-in",
    "open_event_log": "--event-log",
    "cache_age": "--older-than",
    "cache_sources": "--source",
    "cache_stores": "--store",
    "cache_all": "--all",
    "cache_apply": "--apply",
    "cache_admit_legacy": "--admit-legacy",
}


def _version_callback(ctx: typer.Context, value: bool) -> None:
    if value:
        # Annotated when this is a checkout rather than an installed release,
        # so a dev build cannot be mistaken for the tag it is sitting past.
        # See metabrowser.build_version.
        typer.echo(display_version_line(ctx.info_name or "metab", __version__))
        raise typer.Exit()


def _validate_open_in(value: str | None) -> str | None:
    if value is not None and value not in OPEN_IN_CHOICES:
        raise typer.BadParameter(
            f"{value!r} is not one of {', '.join(OPEN_IN_CHOICES)}", param_hint="--open-in"
        )
    return value


def _explicit_params(ctx: typer.Context) -> frozenset[str]:
    """Parameter names the user passed on the command line (not defaults).

    Sources are compared by name because Typer vendors Click: importing
    ``ParameterSource`` from the standalone ``click`` package would compare
    members of a different enum and never match.
    """
    explicit: set[str] = set()
    for name in ctx.params:
        source = ctx.get_parameter_source(name)
        if source is not None and source.name == "COMMANDLINE":
            explicit.add(name)
    return frozenset(explicit)


def _resolve_mode(
    ctx: typer.Context,
    *,
    walk: bool,
    diff: str | None,
    api: str | None,
    show: str | None,
    check_api: bool,
    no_serve: bool,
    remote: str | None,
    plugins: bool,
    plugin: str | None,
    doctor: bool,
    present: bool,
    recent: bool,
    recent_add: bool,
    recent_forget: bool,
    recent_clear: bool,
    cache_list: bool,
    cache_clean: bool,
    settings: bool,
    help_topic: str | None,
) -> str:
    """Pick the single mode for this invocation or reject conflicting flags."""
    selected = [
        label
        for label, on in (
            ("--walk", walk),
            ("--diff", diff is not None),
            ("--api", api is not None),
            ("--show", show is not None),
            ("--check-api", check_api),
            ("--no-serve", no_serve),
            ("--remote", remote is not None),
            ("--plugins", plugins),
            ("--plugin", plugin is not None),
            ("--doctor", doctor),
            ("--present", present),
            ("--settings", settings),
            ("--recent", recent),
            ("--recent-add", recent_add),
            ("--recent-forget", recent_forget),
            ("--recent-clear", recent_clear),
            ("--cache-list", cache_list),
            ("--cache-clean", cache_clean),
            ("--help-topic", help_topic is not None),
        )
        if on
    ]
    if len(selected) > 1:
        ctx.fail(f"mode flags are mutually exclusive; got {' and '.join(selected)}")
    if not selected:
        return "serve"
    return selected[0].lstrip("-")


# Formats each mode can actually produce. An envelope has no text rendering and
# --show's report has no YAML form, so a coerced value would be a flag that
# looks accepted while being ignored -- which is what the rest of this CLI
# promises never to do.
_MODE_FORMATS: dict[str, frozenset[str]] = {
    "api": frozenset({"json", "yaml"}),
    "show": frozenset({"text", "json"}),
    "present": frozenset({"text", "json"}),
    "cache-list": frozenset({"text", "json"}),
    "cache-clean": frozenset({"text", "json"}),
}


def _check_format_applicability(
    ctx: typer.Context, mode: str, fmt: str, explicit: frozenset[str]
) -> None:
    allowed = _MODE_FORMATS.get(mode)
    if allowed is None or "fmt" not in explicit or fmt in allowed:
        return
    ctx.fail(
        f"--format {fmt} is not valid with {_MODE_LABELS[mode]}; "
        f"choose {' or '.join(sorted(allowed))}"
    )


def _check_option_applicability(ctx: typer.Context, mode: str, explicit: frozenset[str]) -> None:
    """Reject explicitly-passed options that do not apply to the mode."""
    checkable = frozenset().union(*_MODE_OPTIONS.values())
    stray = sorted((explicit & checkable) - _MODE_OPTIONS[mode])
    if stray:
        labels = ", ".join(_OPTION_LABELS[name] for name in stray)
        ctx.fail(f"{labels} not valid with {_MODE_LABELS[mode]}")


def _is_plain_local_root(value: str) -> bool:
    """Return True when the grammar would classify *value* as a local path.

    Ordinary local browsing must not import ``metabrowser.cache.urls``: the layout
    contract pins that import set to the route table. A Git source, a named
    rejection, or an SCP-like address still goes through classification.
    """
    if value == "" or value.startswith("-"):
        return False
    if "://" in value or "::" in value:
        return False
    lowered = value.lower()
    if lowered.startswith(("https:", "ssh:", "file:", "http:", "git:")):
        return False
    at = value.find("@")
    return at <= 0 or "/" in value[:at] or ":" not in value[at + 1 :]


# A scheme followed by ``//``, the one spelling that is always a source string. It is
# ``_SCHEME`` in ``cache/urls.py``, repeated because ordinary local browsing must not
# import that module; ``test_explicit_url_pattern_matches_the_grammar`` pins the pair.
_EXPLICIT_URL = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")


def _names_existing_path(value: str) -> bool:
    """Return True when *value* is served as the existing local path it names.

    The rule for ROOT, in order:

    1. An argument that starts with ``scheme://`` is a source string, whatever exists
       on disk. No shell or file manager spells a path that way: the path it would
       name is ``scheme:/rest``, with one slash, and that spelling or ``./scheme://rest``
       reaches it. So a pasted URL opens the same thing in every working directory,
       and a folder cannot stand in, under the local trust profile, for the repository
       a URL names.
    2. Any other argument that names an existing filesystem entry is that path, as it
       was before ROOT was classified: a folder called ``file:notes``, ``a::b``,
       ``me@host:dir``, or ``https:x`` is served, a file is opened, and a symbolic
       link is followed. A dangling link counts, so it gets the local path's error
       rather than a refusal that describes a URL.
    3. Everything else is classified by the grammar, so an scp-like address, a
       malformed URL, or remote-helper syntax that names nothing on disk is refused
       or acquired exactly as the grammar says. Before that, a URL typed without its
       ``https://``, such as ``github.com/octo/demo``, is written in full
       (:func:`_root_in_full`).
    """
    if value == "" or _EXPLICIT_URL.match(value) is not None:
        return False
    return os.path.lexists(value)


# The host that begins an argument with no scheme, such as ``github.com`` in
# ``github.com/octo/demo``: letters, digits, and hyphens in two or more labels joined by
# dots, then a ``/`` or the end. No ``@`` or ``:``, so no user name or port is read.
_LEADING_HOST = re.compile(r"^[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?=/|$)")


def _root_in_full(value: str) -> str:
    """*value*, or the ``https://`` URL it plainly is.

    An argument that names nothing on disk, begins with a host (``_LEADING_HOST``), and
    that a provider's URL reducer claims once ``https://`` is written before it, such as
    ``github.com/octo/demo``, is that URL: as a path it could only be "nothing is at".
    The reducer then accepts or refuses it as it would the full URL. A path that exists
    is still that path (rule 2 of :func:`_names_existing_path`), so a folder named
    ``github.com/octo/demo`` in the working directory is served as before. Core names no
    host: which hosts are a provider's is its reducer's to say.

    Only a host is completed, as the macOS app's Open URL… completes it
    (``OpenURLEntry.corrected`` in ``apps/macos/Sources/ShellCore/Folders/OpenURLPanel.swift``):
    ``octo/demo`` is as much a relative path as a repository, so it stays a path.
    """
    if _LEADING_HOST.match(value) is None or os.path.lexists(value):
        return value
    from metabrowser.cache.providers import url_reducers

    in_full = f"https://{value}"
    if any(reducer.reduce(in_full) is not None for reducer in url_reducers()):
        return in_full
    return value


def _local_root(ctx: typer.Context, value: str) -> Path:
    """The local path *value* names, refused when it exists and cannot be read.

    While ROOT was a path argument, Click made this check: an entry the process may not
    read was a usage error, not a tree that walks or serves as empty. A path that does
    not exist passes, and the mode it reaches says so.
    """
    try:
        os.stat(value)
    except (OSError, ValueError):
        return Path(value)
    if not os.access(value, os.R_OK):
        param = next((param for param in ctx.command.params if param.name == "root"), None)
        raise typer.BadParameter(f"Path {value!r} is not readable.", ctx=ctx, param=param)
    return Path(value)


def _root_required(ctx: typer.Context, mode: str) -> NoReturn:
    """Fail the invocation of *mode*, which needs ROOT, with an example of one."""
    hints = {
        "serve": "e.g. `metab .`",
        "walk": "e.g. `metab . --walk`",
        "api": "e.g. `metab . --api /api/tree`",
        "show": "e.g. `metab . --show README.md`",
        "check-api": "e.g. `metab . --check-api`",
        "no-serve": "e.g. `metab file://repo.git --no-serve`",
        "present": "e.g. `metab . --present`",
        "recent-add": "e.g. `metab . --recent-add`",
        "recent-forget": "e.g. `metab . --recent-forget`",
    }
    hint = hints.get(mode, "pass the required root")
    ctx.fail(f"ROOT is required for {_MODE_LABELS[mode]}; {hint}")


def _classified_root(ctx: typer.Context, root: str | None, mode: str) -> Path | GitSource:
    """Return a local path or a classified Git source, or fail the invocation."""
    if root is None:
        _root_required(ctx, mode)
    root = _root_in_full(root)
    if _is_plain_local_root(root) or _names_existing_path(root):
        return _local_root(ctx, root)
    from metabrowser.cache.providers import url_reducers
    from metabrowser.cache.urls import LocalPath, RejectedRoot, classify_root_argument

    classified = classify_root_argument(root, reducers=url_reducers())
    if isinstance(classified, LocalPath):
        return _local_root(ctx, classified.value)
    if isinstance(classified, RejectedRoot):
        detail = f": {classified.detail}" if classified.detail else ""
        raise CLIError(f"invalid ROOT ({classified.reason}){detail}")
    return classified


def _git_source_closed_message(source: GitSource, *, mode: str) -> str:
    if mode == "walk":
        # The walker reads a filesystem: mtimes, ignore rules, and a record stream
        # a watcher extends. A pinned tree has none of them, and its listing is
        # already complete, so the pin's equivalent is the tree route itself.
        return (
            f"--walk runs the filesystem inventory walker, and a Git source has no "
            f"filesystem to walk ({source.normalized}). Read a pinned tree with "
            "--api '/api/tree?depth=N', or --walk a local directory."
        )
    return (
        f"{source.transport} Git sources are not opened yet "
        f"({source.normalized}) by {_MODE_LABELS[mode]}. Serve, --show, or --api a "
        "file:// or https:// source, or acquire one with --no-serve; ssh stays closed."
    )


def _require_root(ctx: typer.Context, root: str | None, mode: str) -> Path:
    classified = _classified_root(ctx, root, mode)
    if isinstance(classified, Path):
        return classified
    raise CLIError(_git_source_closed_message(classified, mode=mode))


def _refuse_checkout_on_folder(checkout: Path | None) -> None:
    if checkout is not None:
        raise CLIError(
            "--checkout names a checkout for a Git source to borrow objects from, and ROOT "
            "is a local path"
        )


def _open_folder_on(ref: str | None) -> None:
    """Open the folder on a branch or tag of its checkout, or on its files without one.

    Said for every start of the application over a local path, so a ref a command named
    is never left for the next one. The application's startup opens it and refuses a
    root with no checkout, or a ref the checkout lacks (``checkout_revisions.py``).
    """

    from metabrowser.checkout_revisions import open_on_ref

    open_on_ref(ref)


def _refuse_ref_on_source(ref: str | None) -> None:
    if ref is not None:
        raise CLIError(
            "--ref names a branch or tag of a local checkout, and ROOT is a Git source; "
            "name the branch or tag in the URL"
        )


def _reject_root(ctx: typer.Context, root: str | None, mode: str) -> None:
    if root is not None:
        message = f"ROOT is not used with {_MODE_LABELS[mode]}"
        if mode == "remote":
            message += "; pass the remote directory with --path"
        ctx.fail(message)


_app = typer.Typer(add_completion=False)


@_app.command(
    name="metab",
    epilog=(
        "Examples:\n\n"
        "metab .\n\n"
        "metab ./path/to/directory --no-open\n\n"
        "metab . --walk --format json\n\n"
        "metab . --api '/api/tree?depth=2'\n\n"
        "metab . --show README.md\n\n"
        "metab . --check-api\n\n"
        "metab file:///path/to/repo.git\n\n"
        "metab file:///path/to/repo.git --no-serve\n\n"
        "metab --remote example-host --path /srv/shared-files\n\n"
        "metab ./notes/report.md --present\n\n"
        "metab --event-log\n\n"
        "metab --plugins\n\n"
        "Setup: metab --doctor; metab --help-topic installation\n\n"
        "Git history and public clones need Git.\n\n"
        "Private GitHub access and fresh PR data also need signed-in gh.\n\n"
        "Manuals: metab --help-topic index\n\n"
        "Guide: https://github.com/jlevy/metabrowser/blob/main/docs/reference-cli.md"
    ),
)
def _metab(
    ctx: typer.Context,
    root: str | None = typer.Argument(
        None,
        help=(
            "Root directory to serve, check, or walk; a file may be served directly. "
            "https, ssh, and file:// clone URLs and GitHub web URLs are Git sources, "
            "not local paths. An https:// or file:// source is acquired into the cache "
            "and opened at the commit its URL selects, or its default branch's, always "
            "untrusted; --no-serve only acquires it; ssh stays closed. "
            "With no ROOT and no mode, prints help."
        ),
        show_default=False,
    ),
    cache_dir: Path | None = typer.Option(
        None,
        "--cache-dir",
        help="Exact cache directory; overrides METABROWSER_CACHE_DIR and XDG_CACHE_HOME.",
        rich_help_panel=_PANEL_SHARED,
    ),
    config_dir: Path | None = typer.Option(
        None,
        "--config-dir",
        help="Exact configuration directory; overrides METABROWSER_CONFIG_DIR and XDG_CONFIG_HOME.",
        rich_help_panel=_PANEL_SHARED,
    ),
    checkout: Path | None = typer.Option(
        None,
        "--checkout",
        metavar="PATH",
        help="Borrow objects from this checkout of the Git source instead of cloning, so "
        "only what it lacks is fetched. Remembered from then on; never written to. "
        "Applies when serving, --api, --show, --check-api, and --no-serve on a Git source.",
        rich_help_panel=_PANEL_SHARED,
        show_default=False,
    ),
    ref: str | None = typer.Option(
        None,
        "--ref",
        metavar="NAME",
        help="Open a local checkout on this branch, tag, remote-tracking branch, or commit "
        "ID, read from its Git objects, where it would open on its working tree. Nothing "
        "is checked out or written. ROOT must be the repository's root. Applies when "
        "serving and to --api, --show, and --check-api.",
        rich_help_panel=_PANEL_SHARED,
        show_default=False,
    ),
    open_event_log: bool = typer.Option(
        False,
        "--event-log",
        help="Open Metabrowser's own event log: ROOT is the directory a served metab "
        "writes it to (under METABROWSER_STATE_DIR, else XDG_STATE_HOME/metabrowser, else "
        "~/.local/state/metabrowser), and serving opens its newest segment as spans and "
        "latencies. Applies when serving and to --api, --show, --walk, and --check-api.",
        rich_help_panel=_PANEL_SHARED,
    ),
    # ── Mode selectors ─────────────────────────────────────────────
    settings: bool = typer.Option(
        False,
        "--settings",
        help="List global settings and their defaults; use --set or --reset to change one.",
        rich_help_panel=_PANEL_MODES,
    ),
    set_setting: tuple[str, str] | None = typer.Option(
        None,
        "--set",
        metavar="NAME VALUE",
        help="Save a global setting (--settings only). Saving its default removes the override.",
        rich_help_panel="Settings (--settings)",
    ),
    reset_setting: str | None = typer.Option(
        None,
        "--reset",
        metavar="NAME",
        help="Remove one global setting override (--settings only).",
        rich_help_panel="Settings (--settings)",
    ),
    walk: bool = typer.Option(
        False,
        "--walk",
        help="Walk ROOT with the inventory walker and dump the result (no server).",
        rich_help_panel=_PANEL_MODES,
    ),
    diff: str | None = typer.Option(
        None,
        "--diff",
        metavar="SPEC",
        help=(
            "Show a change set: BASE..TARGET, one revision (against its first "
            "parent), or a .patch/.diff file under ROOT."
        ),
        rich_help_panel=_PANEL_MODES,
    ),
    diff_patch: str | None = typer.Option(
        None,
        "--diff-patch",
        metavar="PATH",
        help="Print one changed file's hunks from the comparison (--diff only).",
        rich_help_panel=_PANEL_DIFF,
    ),
    diff_check: bool = typer.Option(
        False,
        "--diff-check",
        help="Run the apply oracle: rebuild the target tree and compare hashes (--diff only).",
        rich_help_panel=_PANEL_DIFF,
    ),
    api: str | None = typer.Option(
        None,
        "--api",
        metavar="ROUTE",
        help="Issue one /api/ route through the real request stack and print the "
        "normalized envelope (no browser, no listening port).",
        rich_help_panel=_PANEL_MODES,
    ),
    show: str | None = typer.Option(
        None,
        "--show",
        metavar="PATH",
        help="Report the four layers for one selection: route, kind, views, and a model summary.",
        rich_help_panel=_PANEL_MODES,
    ),
    data: Path | None = typer.Option(
        None,
        "--data",
        metavar="FILE",
        help="Send FILE as the request body, making the request a POST (--api only). "
        "- reads it from standard input.",
        rich_help_panel=_PANEL_API,
    ),
    check_api: bool = typer.Option(
        False,
        "--check-api",
        help="Run the navigation API scenario without a browser or listening port.",
        rich_help_panel=_PANEL_MODES,
    ),
    no_serve: bool = typer.Option(
        False,
        "--no-serve",
        help="Acquire a file:// or https:// Git source into the cache without starting a server.",
        rich_help_panel=_PANEL_MODES,
    ),
    remote: str | None = typer.Option(
        None,
        "--remote",
        metavar="HOST",
        help="SSH into HOST, start metab there, and tunnel it to localhost. "
        "Pass the remote directory with --path.",
        rich_help_panel=_PANEL_MODES,
        show_default=False,
    ),
    plugins: bool = typer.Option(
        False,
        "--plugins",
        help="List every discovered plugin.",
        rich_help_panel=_PANEL_MODES,
    ),
    plugin: str | None = typer.Option(
        None,
        "--plugin",
        metavar="NAME",
        help="Print the full resolved manifest for one plugin.",
        rich_help_panel=_PANEL_MODES,
        show_default=False,
    ),
    doctor: bool = typer.Option(
        False,
        "--doctor",
        help="Diagnose the runtime, Git, GitHub CLI, paths, and plugins. Show remedies for setup "
        "issues. Use --json for automation; blocking problems exit nonzero.",
        rich_help_panel=_PANEL_MODES,
    ),
    present: bool = typer.Option(
        False,
        "--present",
        help="Hand ROOT, a folder, a file, or a GitHub URL, to the Metabrowser macOS app "
        "through LaunchServices and report what was sent. Clones and serves nothing. "
        f"Exit {PRESENT_REFUSED_EXIT_CODE} when ROOT cannot be presented, "
        f"{PRESENT_NO_APP_EXIT_CODE} when no app takes it, "
        f"{PRESENT_BLOCKED_EXIT_CODE} when LaunchServices could not be asked or refused it.",
        rich_help_panel=_PANEL_MODES,
    ),
    recent: bool = typer.Option(
        False,
        "--recent",
        help="List the recent targets: the folders and repositories opened lately, "
        "most recent first. A serve records its ROOT when run at a terminal or with "
        "METABROWSER_RECORD_RECENT=1.",
        rich_help_panel=_PANEL_MODES,
    ),
    recent_add: bool = typer.Option(
        False,
        "--recent-add",
        help="Record ROOT as a recent target, as serving it would, without serving.",
        rich_help_panel=_PANEL_MODES,
    ),
    recent_forget: bool = typer.Option(
        False,
        "--recent-forget",
        help="Remove ROOT from the recent targets.",
        rich_help_panel=_PANEL_MODES,
    ),
    recent_clear: bool = typer.Option(
        False,
        "--recent-clear",
        help="Empty the list of recent targets.",
        rich_help_panel=_PANEL_MODES,
    ),
    cache_list: bool = typer.Option(
        False,
        "--cache-list",
        help="Inspect repository cache entries, their allocated size, and recorded age.",
        rich_help_panel=_PANEL_MODES,
    ),
    cache_clean: bool = typer.Option(
        False,
        "--cache-clean",
        help="Preview selected repository cache removals. Add --apply to delete them.",
        rich_help_panel=_PANEL_MODES,
    ),
    cache_age: str | None = typer.Option(
        None,
        "--older-than",
        metavar="DAYS",
        help="Select entries last used more than this many days ago (e.g. 30d).",
        rich_help_panel=_PANEL_CACHE,
    ),
    cache_sources: list[str] = typer.Option(
        [],
        "--source",
        metavar="SLUG",
        help="Select this exact cache source. Repeatable.",
        rich_help_panel=_PANEL_CACHE,
    ),
    cache_stores: list[str] = typer.Option(
        [],
        "--store",
        metavar="KEY",
        help="Select this exact Git store. Repeatable.",
        rich_help_panel=_PANEL_CACHE,
    ),
    cache_all: bool = typer.Option(
        False,
        "--all",
        help="Select every managed cache payload.",
        rich_help_panel=_PANEL_CACHE,
    ),
    cache_apply: bool = typer.Option(
        False,
        "--apply",
        help="Permanently remove the selected payloads from an idle cache.",
        rich_help_panel=_PANEL_CACHE,
    ),
    cache_admit_legacy: bool = typer.Option(
        False,
        "--admit-legacy",
        help="Allow whole-cache cleanup on a recognized older layout after stopping old clients.",
        rich_help_panel=_PANEL_CACHE,
    ),
    # ── Shared options ─────────────────────────────────────────────
    path: str = typer.Option(
        "",
        "--path",
        help="Serve and present: relative path from ROOT to select on launch. "
        "Walk: subtree for a JSON/YAML all-at-once tree envelope. "
        "Remote: remote directory to serve (required).",
        rich_help_panel=_PANEL_SHARED,
        show_default=False,
    ),
    no_open: bool = typer.Option(
        False,
        "--no-open",
        help="Don't auto-open the browser (serve and remote modes).",
        rich_help_panel=_PANEL_SHARED,
    ),
    plugins_dir: list[Path] | None = typer.Option(
        None,
        "--plugins-dir",
        help="Extra plugin directory; each subdirectory containing manifest.toml "
        "is loaded. May be passed multiple times. Combines additively with "
        "the METABROWSER_PLUGINS_DIRS env var (env-var dirs first, then CLI; "
        "deduped). Applies when serving, checking APIs, issuing --api or --show, and to the plugin modes.",
        rich_help_panel=_PANEL_SHARED,
        show_default=False,
    ),
    log_level: str = typer.Option(
        "",
        "--log-level",
        callback=validate_log_level,
        metavar="LEVEL",
        help="Log verbosity: DEBUG, INFO, WARNING, ERROR, CRITICAL. "
        "DEBUG traces the inventory walker (rewalk targets + resolved paths). "
        "Overrides METABROWSER_LOG_LEVEL. Applies when serving, walking, issuing "
        "--api or --show, checking APIs, or acquiring with --no-serve.",
        rich_help_panel=_PANEL_SHARED,
        show_default=False,
    ),
    untrusted: bool = typer.Option(
        False,
        "--untrusted",
        help="Conservative content-trust profile: turn active content off, as "
        "--no-active-content does, and keep mutations off. Individual flags "
        "override it. Env: METAB_UNTRUSTED=1. Applies when serving and to "
        "--api, --show, and --check-api.",
        rich_help_panel=_PANEL_SHARED,
    ),
    no_active_content: bool = typer.Option(
        False,
        "--no-active-content",
        help="Turn active content off: Markdown renders as inert markup, the "
        "page carries a strict Content-Security-Policy, and /raw omits "
        "allow-scripts from its sandbox. Env: METAB_ACTIVE_CONTENT=0. "
        "Applies when serving and to --api, --show, and --check-api.",
        rich_help_panel=_PANEL_SHARED,
    ),
    allow_edits: bool = typer.Option(
        False,
        "--allow-edits",
        help="Publish the mutations capability as on. No write route consumes "
        "it yet. Env: METAB_ALLOW_EDITS=1. Overrides --untrusted for "
        "mutations. Applies when serving and to --api, --show, and --check-api.",
        rich_help_panel=_PANEL_SHARED,
    ),
    # ── Serve options ──────────────────────────────────────────────
    port: int = typer.Option(
        DEFAULT_BROWSER_PORT,
        "--port",
        min=1,
        max=MAX_TCP_PORT,
        help="Server port.",
        rich_help_panel=_PANEL_SERVE,
    ),
    host: str = typer.Option(
        "127.0.0.1",
        "--host",
        help="Host to bind to. A concrete value is automatically permitted by "
        "the Host-header allowlist; wildcard binds (0.0.0.0, ::) use "
        "loopback for the local URL, and additional trusted names can be "
        "allowed with METABROWSER_ALLOWED_HOSTS (see SECURITY.md).",
        rich_help_panel=_PANEL_SERVE,
    ),
    exit_on_eof: bool = typer.Option(
        False,
        "--exit-on-eof",
        help="Stop serving when stdin closes, as it does when the process that "
        "started the server and holds its stdin exits, even by crashing. "
        "It also marks the macOS app's start: on a loopback bind, outside a remote "
        "session, a loopback client is then sent its answers uncompressed.",
        rich_help_panel=_PANEL_SERVE,
    ),
    # ── Walk options ───────────────────────────────────────────────
    fmt: str = typer.Option(
        "text",
        "--format",
        callback=validate_format,
        metavar="FORMAT",
        help="Output format: text (human report) | json | yaml. "
        "Walk and diff: json/yaml dump the exact data the browser consumes. "
        "Show: json reports the four layers as an object. "
        "Present: json prints the target or the report as one object. "
        "Api: json or yaml prints the envelope alone, so stdout parses; "
        "unset prints the route and status above it, as JSON.",
        rich_help_panel=_PANEL_SHARED,
    ),
    stream: bool = typer.Option(
        False,
        "--stream/--all-at-once",
        help="Streaming emits one walker record per line (json→JSONL, yaml→doc stream), "
        "in walk order (the SSE upsert surface). All-at-once emits the full /api/tree "
        "envelope. Ignored for --format text.",
        rich_help_panel=_PANEL_WALK,
    ),
    detail: str = typer.Option(
        "all",
        "--detail",
        callback=validate_detail,
        metavar="LEVEL",
        help="Text-report detail: summary | dirs | all (only with --format text).",
        rich_help_panel=_PANEL_WALK,
    ),
    max_depth: int = typer.Option(
        20,
        "--max-depth",
        min=0,
        help="Max walk depth.",
        rich_help_panel=_PANEL_WALK,
    ),
    max_files: int | None = typer.Option(
        None,
        "--max-files",
        min=1,
        help="Max files before truncation for this walk; otherwise use the global inventory_max_files setting.",
        rich_help_panel=_PANEL_WALK,
    ),
    # ── Walk filter options ───────────────────────────────────────
    # The nav filter bar's own vocabulary, so "which folders survive this
    # filter, and what do they add up to" is answerable from a terminal
    # instead of from a browser. Same projection the /api/tree route uses.
    filter_type: list[str] = typer.Option(
        [],
        "--type",
        metavar="TOKEN",
        help="Keep only files of this type: an extension (.md, .min.js) or a whole "
        "filename (README). Repeatable, or comma-separated.",
        rich_help_panel=_PANEL_WALK,
    ),
    filter_age: str = typer.Option(
        "",
        "--age",
        callback=validate_age,
        metavar="WINDOW",
        help=f"Keep only files modified within a window: {', '.join(RECENCY_WINDOW_CHOICES)}.",
        rich_help_panel=_PANEL_WALK,
    ),
    filter_min_size: str = typer.Option(
        "",
        "--min-size",
        callback=validate_min_size,
        metavar="SIZE",
        help="Walk and cache: select items at least this large. Bytes or a k/m/g suffix (10m).",
        rich_help_panel=_PANEL_SHARED,
    ),
    filter_ignored: bool = typer.Option(
        True,
        "--ignored/--no-ignored",
        help="Include gitignored entries in the filtered result.",
        rich_help_panel=_PANEL_WALK,
    ),
    # ── API check options ─────────────────────────────────────────
    index_timeout: float = typer.Option(
        60.0,
        "--index-timeout",
        min=0.1,
        metavar="SECONDS",
        help="Maximum time to wait for the inventory to finish. "
        "Applies to --api, --show, and --check-api.",
        rich_help_panel=_PANEL_SHARED,
    ),
    # ── Remote options ─────────────────────────────────────────────
    base_port: int = typer.Option(
        DEFAULT_BROWSER_PORT,
        "--base-port",
        min=1,
        max=MAX_TCP_PORT,
        help="Starting port for local + remote port search (walks upward).",
        rich_help_panel=_PANEL_REMOTE,
    ),
    ssh_options: str = typer.Option(
        "",
        "--ssh-options",
        help="Extra SSH flags (e.g. '-i ~/.ssh/mykey').",
        rich_help_panel=_PANEL_REMOTE,
        show_default=False,
    ),
    gcp: bool = typer.Option(
        False,
        "--gcp",
        help="Use gcloud compute ssh instead of plain ssh.",
        rich_help_panel=_PANEL_REMOTE,
    ),
    zone: str = typer.Option(
        "us-central1-b",
        "--zone",
        help="GCP zone (only with --gcp).",
        rich_help_panel=_PANEL_REMOTE,
    ),
    project: str = typer.Option(
        "",
        "--project",
        help="GCP project (only with --gcp).",
        rich_help_panel=_PANEL_REMOTE,
        show_default=False,
    ),
    # ── Plugin options ─────────────────────────────────────────────
    as_json: bool = typer.Option(
        False,
        "--json",
        help="Emit structured JSON (plugin modes, --recent, and --settings).",
        rich_help_panel=_PANEL_SHARED,
    ),
    # ── Present options ────────────────────────────────────────────
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Resolve ROOT and print where --present would open it and why, looking the "
        "app up but sending nothing and starting no server.",
        rich_help_panel=_PANEL_PRESENT,
    ),
    app_bundle_id: str | None = typer.Option(
        None,
        "--app-bundle-id",
        metavar="ID",
        help="The app to hand ROOT to, by bundle identifier, instead of the release build "
        "and then the development build. Env: METABROWSER_APP_BUNDLE_ID.",
        rich_help_panel=_PANEL_PRESENT,
        show_default=False,
    ),
    open_in: str | None = typer.Option(
        None,
        "--open-in",
        metavar="WHERE",
        callback=_validate_open_in,
        help="Where --present opens ROOT: auto (the app when an installed build takes it, "
        "otherwise a browser on a metab server started for it), app (the app or "
        f"nowhere), or browser. Env: {OPEN_IN_ENV}; otherwise open_in in config.yml; "
        "default auto.",
        rich_help_panel=_PANEL_PRESENT,
        show_default=False,
    ),
    # ── General ────────────────────────────────────────────────────
    help_topic: str | None = typer.Option(
        None,
        "--help-topic",
        metavar="TOPIC",
        help="Read an installed manual. Use 'index' for the topic list.",
        show_default=False,
    ),
    show_version: bool = typer.Option(
        False,
        "--version",
        is_eager=True,
        callback=_version_callback,
        help="Show the installed version and exit.",
    ),
) -> None:
    """Browse local files from your web browser, with extensible plugin-based
    rendering of Markdown, code, JSON, YAML, logs, and other files.

    Serving is the default: `metab .` serves the current directory and opens
    it in your browser. Select another operation with a mode flag.

    Data modes read the same server the browser reads, without a browser or a
    listening port: --api issues one route, --show reports the four layers
    behind one selection, --walk dumps the inventory, --diff shows a change
    set. A file:// or https:// Git source, or a GitHub web URL, is served, shown,
    or checked at the commit it selects under the untrusted profile; --no-serve
    only acquires it into the cache. Diagnostics: --check-api, --plugins,
    --plugin, --doctor.
    Remote serving: --remote. --present opens ROOT in the macOS app or a browser.
    --event-log opens Metabrowser's own event log.
    Recent targets: --recent, --recent-add, --recent-forget, --recent-clear.
    Repository cache: --cache-list and --cache-clean.
    """
    mode = _resolve_mode(
        ctx,
        walk=walk,
        diff=diff,
        api=api,
        show=show,
        check_api=check_api,
        no_serve=no_serve,
        remote=remote,
        plugins=plugins,
        plugin=plugin,
        doctor=doctor,
        present=present,
        recent=recent,
        recent_add=recent_add,
        recent_forget=recent_forget,
        recent_clear=recent_clear,
        cache_list=cache_list,
        cache_clean=cache_clean,
        settings=settings,
        help_topic=help_topic,
    )
    explicit = _explicit_params(ctx)
    _check_option_applicability(ctx, mode, explicit)
    _check_format_applicability(ctx, mode, fmt, explicit)
    if mode == "help-topic":
        _reject_root(ctx, root, mode)
        if cache_dir is not None or config_dir is not None:
            ctx.fail("--cache-dir and --config-dir are not valid with --help-topic")
        from metabrowser.cli.help_topics import print_topic

        assert help_topic is not None
        print_topic(help_topic)
        return

    for variable, directory in (
        ("METABROWSER_CACHE_DIR", cache_dir),
        ("METABROWSER_CONFIG_DIR", config_dir),
    ):
        if directory is not None:
            previous = os.environ.get(variable)

            def restore(name: str = variable, value: str | None = previous) -> None:
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

            ctx.call_on_close(restore)
            os.environ[variable] = str(directory.absolute())
    if mode in {"api", "check-api", "no-serve", "show", "cache-list", "cache-clean"} or (
        mode == "serve" and (root is not None or open_event_log)
    ):
        from metabrowser.storage_lease import cache_use_scope

        ctx.with_resource(cache_use_scope(reuse=True))
    if open_event_log:
        if root is not None:
            ctx.fail("--event-log names the folder to open; ROOT is not used with it")
        from metabrowser.cli.event_log_cli import event_log_directory, newest_segment

        log_directory = event_log_directory()
        root = str(log_directory)
        if mode == "serve" and not path:
            path = newest_segment(log_directory)

    if mode == "serve":
        # Only the macOS app's start, held by its stdin, says the client is on this machine;
        # a browser metab opens can be a laptop's through $BROWSER, and every release's
        # --remote starts the far server without it (metabrowser.delivery).
        local_client = exit_on_eof
        if root is None and not explicit:
            typer.echo(ctx.get_help())
            raise typer.Exit()
        if exit_on_eof and root is not None:
            # First, before anything that can block: reading ROOT, dotenv files, the
            # server's imports, a Git source's acquisition. A parent that dies while
            # startup is held on a slow disk must still stop the server. A missing ROOT
            # is a usage error found without the disk, so it is reported first.
            stop_when_stdin_closes()
        classified = _classified_root(ctx, root, mode)
        if isinstance(classified, Path):
            _refuse_checkout_on_folder(checkout)
            _open_folder_on(ref)
            run_serve(
                classified,
                path=path,
                port=port,
                host=host,
                no_open=no_open,
                local_client=local_client,
                plugins_dir=plugins_dir,
                log_level=log_level,
                untrusted=untrusted,
                no_active_content=no_active_content,
                allow_edits=allow_edits,
            )
        else:
            _refuse_ref_on_source(ref)
            from metabrowser.cli.git_pin_cli import run_serve_pin

            run_serve_pin(
                classified,
                path=path,
                port=port,
                host=host,
                no_open=no_open,
                local_client=local_client,
                plugins_dir=plugins_dir,
                log_level=log_level,
                no_active_content=no_active_content,
                allow_edits=allow_edits,
                checkout=checkout,
            )
    elif mode == "settings":
        _reject_root(ctx, root, mode)
        from metabrowser.cli.settings_cli import run_settings

        run_settings(set_value=set_setting, reset=reset_setting, as_json=as_json)
    elif mode == "walk":
        if max_files is None:
            from metabrowser.user_settings import inventory_max_files

            max_files = inventory_max_files()
        run_walk(
            _require_root(ctx, root, mode),
            fmt=fmt,
            stream=stream,
            subpath=path,
            detail=detail,
            max_depth=max_depth,
            max_files=max_files,
            log_level=log_level,
            types=tuple(filter_type),
            age=filter_age,
            min_size=filter_min_size,
            include_ignored=filter_ignored,
        )
    elif mode == "diff":
        assert diff is not None
        # Imported in its branch, as the `api`, `no-serve` and `show` modes below are:
        # the Git diff adapter loads the revision tree source, which no other mode on a
        # local folder needs.
        from metabrowser.cli.diff_cli import run_diff

        run_diff(
            _require_root(ctx, root, mode),
            spec=diff,
            fmt=fmt,
            patch_path=diff_patch,
            check=diff_check,
        )
    elif mode == "api":
        assert api is not None
        from metabrowser.cli.api_cli import run_api

        # Only the unset default is reinterpreted; an explicit --format text is refused
        # above rather than silently becoming json. Unset is the transcript every golden
        # pins; a format asked for is that document alone on stdout, for a tool to parse.
        api_fmt, api_headers = ("json", True) if fmt == "text" else (fmt, False)
        classified = _classified_root(ctx, root, mode)
        if isinstance(classified, Path):
            _refuse_checkout_on_folder(checkout)
            _open_folder_on(ref)
            run_api(
                classified,
                route=api,
                fmt=api_fmt,
                headers=api_headers,
                data=data,
                plugins_dir=plugins_dir,
                log_level=log_level,
                index_timeout_s=index_timeout,
                untrusted=untrusted,
                no_active_content=no_active_content,
                allow_edits=allow_edits,
            )
        else:
            _refuse_ref_on_source(ref)
            from metabrowser.cli.acquire_cli import is_cache_inspect_route, run_api_after_acquire

            if is_cache_inspect_route(api):
                run_api_after_acquire(
                    classified,
                    route=api,
                    fmt=api_fmt,
                    headers=api_headers,
                    data=data,
                    plugins_dir=plugins_dir,
                    log_level=log_level,
                    index_timeout_s=index_timeout,
                    untrusted=untrusted,
                    no_active_content=no_active_content,
                    allow_edits=allow_edits,
                    checkout=checkout,
                )
            else:
                from metabrowser.cli.git_pin_cli import run_pin_api

                run_pin_api(
                    classified,
                    route=api,
                    fmt=api_fmt,
                    headers=api_headers,
                    data=data,
                    plugins_dir=plugins_dir,
                    log_level=log_level,
                    index_timeout_s=index_timeout,
                    no_active_content=no_active_content,
                    allow_edits=allow_edits,
                    checkout=checkout,
                )
    elif mode == "no-serve":
        from metabrowser.cli.acquire_cli import run_no_serve

        run_no_serve(_classified_root(ctx, root, mode), log_level=log_level, checkout=checkout)
    elif mode == "show":
        assert show is not None
        from metabrowser.cli.show_cli import run_show

        classified = _classified_root(ctx, root, mode)
        if isinstance(classified, Path):
            _refuse_checkout_on_folder(checkout)
            _open_folder_on(ref)
            run_show(
                classified,
                path=show,
                fmt=fmt,
                plugins_dir=plugins_dir,
                log_level=log_level,
                index_timeout_s=index_timeout,
                untrusted=untrusted,
                no_active_content=no_active_content,
                allow_edits=allow_edits,
                revision=ref is not None,
            )
        else:
            _refuse_ref_on_source(ref)
            from metabrowser.cli.git_pin_cli import run_show_after_acquire

            run_show_after_acquire(
                classified,
                path=show,
                fmt=fmt,
                plugins_dir=plugins_dir,
                log_level=log_level,
                index_timeout_s=index_timeout,
                no_active_content=no_active_content,
                allow_edits=allow_edits,
                checkout=checkout,
            )
    elif mode == "check-api":
        classified = _classified_root(ctx, root, mode)
        if isinstance(classified, Path):
            _refuse_checkout_on_folder(checkout)
            _open_folder_on(ref)
            from metabrowser.cli.check_api import run_api_check

            run_api_check(
                classified,
                plugins_dir=plugins_dir,
                log_level=log_level,
                index_timeout_s=index_timeout,
                untrusted=untrusted,
                no_active_content=no_active_content,
                allow_edits=allow_edits,
                revision=ref is not None,
            )
        else:
            _refuse_ref_on_source(ref)
            from metabrowser.cli.git_pin_cli import run_pin_api_check

            run_pin_api_check(
                classified,
                plugins_dir=plugins_dir,
                log_level=log_level,
                index_timeout_s=index_timeout,
                no_active_content=no_active_content,
                allow_edits=allow_edits,
                checkout=checkout,
            )
    elif mode == "present":
        if open_in == "browser" and "app_bundle_id" in explicit:
            ctx.fail("--app-bundle-id not valid with --open-in browser, which looks for no app")
        # A sandbox rule for `metab --present` matches whatever follows it, so an option
        # that chose another configuration directory would let the command it limits lift
        # `present_browser: false` (`open_in.py` `browser_delivery_allowed`).
        if "config_dir" in explicit:
            ctx.fail("--config-dir not valid with --present, so no option lifts present_browser")
        if root is None:
            _root_required(ctx, mode)
        root = _root_in_full(root)
        from metabrowser.cli.present import run_present

        run_present(
            root,
            local=_is_plain_local_root(root) or _names_existing_path(root),
            path=path,
            dry_run=dry_run,
            as_json=fmt == "json",
            app_bundle_id=app_bundle_id,
            open_in=open_in,
        )
    elif remote is not None:
        _reject_root(ctx, root, mode)
        if not path:
            ctx.fail("--remote requires --path with the remote directory to serve")
        run_remote(
            remote,
            path=path,
            base_port=base_port,
            no_open=no_open,
            ssh_options=ssh_options,
            gcp=gcp,
            zone=zone,
            project=project,
        )
    elif plugin is not None:
        _reject_root(ctx, root, mode)
        show_plugin(plugin, plugins_dir, as_json=as_json)
    elif mode == "plugins":
        _reject_root(ctx, root, mode)
        list_plugins(plugins_dir, as_json=as_json)
    elif mode in {"cache-list", "cache-clean"}:
        _reject_root(ctx, root, mode)
        from metabrowser.cli.cache_cli import run_cache_command

        run_cache_command(
            ctx,
            clean=cache_clean,
            older_than=cache_age,
            min_size=filter_min_size if "filter_min_size" in explicit else None,
            sources=cache_sources,
            stores=cache_stores,
            all_entries=cache_all,
            apply=cache_apply,
            admit_legacy=cache_admit_legacy,
            as_json=fmt == "json",
        )
    elif mode in {"recent", "recent-add", "recent-forget", "recent-clear"}:
        # Imported in its branch, as the other modes' modules are: owner-only storage is
        # nothing `--version` or a data mode loads.
        from metabrowser.cli import recent_cli

        if mode == "recent":
            _reject_root(ctx, root, mode)
            recent_cli.list_recent(as_json=as_json)
        elif mode == "recent-clear":
            _reject_root(ctx, root, mode)
            recent_cli.clear_recent()
        elif mode == "recent-add":
            recent_cli.add_recent(_classified_root(ctx, root, mode))
        else:
            recent_cli.forget_recent(_classified_root(ctx, root, mode))
    else:
        _reject_root(ctx, root, mode)
        doctor_plugins(plugins_dir, as_json=as_json)


def _run_cli(argv: list[str], *, prog_name: str | None = None) -> None:
    """Run the CLI with explicit arguments and shared error handling."""
    original_stdout = sys.stdout
    original_stderr = sys.stderr
    stdout = PipeTrackingStream(original_stdout)
    stderr = PipeTrackingStream(original_stderr)
    sys.stdout = cast(TextIO, stdout)
    sys.stderr = cast(TextIO, stderr)

    def silence_broken() -> bool:
        if stdout.broken_pipe:
            silence_broken_pipe(original_stdout)
        if stderr.broken_pipe:
            silence_broken_pipe(original_stderr)
        return stdout.broken_pipe or stderr.broken_pipe

    try:
        try:
            _app(args=argv, prog_name=prog_name)
        except CLIError as exc:
            typer.echo(f"Error: {exc}", err=True)
            raise SystemExit(1) from None
    except SystemExit as exc:
        # A command that went on after a write to a closed stream, as a clone's
        # progress does, still holds that text in the stream's buffer. Left there, it
        # fails the interpreter's flush at exit, which turns a success into status 120.
        if silence_broken() and exc.code == 1:
            return
        raise
    except BrokenPipeError:
        if not silence_broken():
            raise
    else:
        silence_broken()
    finally:
        sys.stdout = original_stdout
        sys.stderr = original_stderr


def main() -> None:
    """Console-script entry point for `metab` and its `metabrowser` alias."""
    _run_cli(sys.argv[1:])


if __name__ == "__main__":
    main()
