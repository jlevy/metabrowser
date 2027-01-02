"""The checks of ``metab --doctor``: the plugins, ``open_in``, this ``metab``, Git, the
two directories, and the event log.

``doctor_plugins`` (:mod:`metabrowser.cli.plugins`) validates the plugins, reports where
``--present`` opens a target (``open_in``) and GitHub CLI's sign-in (``github``), and
builds the checks here with :func:`doctor_checks`. Each check reads what is there and
changes nothing.

=============  ==================================================================  =========
``id``         What it checks                                                      Worst
=============  ==================================================================  =========
``plugins``    Every plugin and the packaged cache record contracts; each problem  problem
               is a detail
``open_in``    Where ``--present`` opens a target, and the app it would find       problem
``metab``      Its version, executable, Python, YAML parsers, and                warning
               installation. Its app minimum comes from the app running the check
               (:data:`DOCTOR_APP_ENV`), or else the one ``open_in`` found
``git``        The ``git`` on ``PATH`` against the cloning floor                   warning
               (``ACQUISITION_MINIMUM``), a partial clone's
               (``PARTIAL_CLONE_GIT_MINIMUM``), and the release that reads
               file ages on a Git revision (``FILE_AGES_GIT_MINIMUM``)
``config``     The configuration directory resolves, is private or can be          problem
               created, and its ``config.yml`` is one this release reads; an
               override the app's servers do not get is a warning
``cache``      The cache directory resolves, is private and writable or can be     problem
               created, and is apart from the configuration; an override the
               app's servers do not get, or free space below
               the reserve a first clone leaves free, is a warning
``cache_filesystem``  The cache directory's backing mount, filesystem type, and    problem
               SQLite WAL safety; an auto-relocated default cache is a warning,
               and an explicit or un-relocatable non-local cache is a problem
``fonts``      Curated cached fontsets (``kpress``, ``public``, ``hanken``, ``hyperlegible``, ``noto``, ``plex``)   warning
               fontset YAML under ``fonts/installed/``; browsing falls back to
               system fonts when uncached or offline
``event_log``  This environment's event-log policy, saved storage, and what a    warning
               server leaves out; an environment that turns it off, or a state
               directory that cannot hold it, is a warning
``skill``      Managed Agent Skill installation (global or project); emits a     warning
               calm ``info`` row with install guidance when absent, ``ok`` when
               current, and ``warning`` when outdated or locally modified
=============  ==================================================================  =========

A ``problem`` makes the doctor exit 1, and the report's ``problems`` lists it, the
plugins' and ``open_in``'s one by one. Inspect the check for the affected operation:
``open_in`` can block ``--present`` handoff while local folder serving still works. A
``warning`` is a setup some work needs, cloning or the app, and never changes the exit
status, as GitHub's state does not. A configuration directory that is a problem is
reported once, by ``config``: ``open_in``, which reads its settings there, notes that it
could not. uv has no check: ``metab`` never runs it, and the ``metab`` check names it only
in the step that upgrades a uv install. None of the local setup checks in this module
opens a network connection; the separate provider status report (``github`` via
:mod:`metabrowser.builtin_plugins.github.gh_status`) contacts GitHub through
``gh auth status`` unless ``--offline`` or ``METABROWSER_OFFLINE`` is set.

The text output prints the plugin verdict and ``open_in`` as its first lines and the
other checks after GitHub's section.

**The JSON shape** (``--doctor --json``), which the macOS app's Check Setup… decodes and
the golden ``tests/golden/cli-doctor.tryscript.md`` pins: ``checks`` is a list in the order
above, each an object with

- ``id``: one of the ids above (plus any availability-bearing plugin check ids); ``title``: its name for a person;
- ``state``: ``ok``, ``info``, ``warning``, or ``problem``;
- ``summary``: one sentence;
- ``details``: a list of ``{"name": …, "value": …}``, both strings, in display order;
- ``remedy``: ``null``, or ``{"text": …, "command": …, "url": …}``, where ``command`` is a
  shell command to copy as it is and ``url`` a page to open, either ``null``.

``title``, ``summary``, ``details``, and ``remedy.text`` are display text that no reader
parses, and a detail's ``name`` is a label, not a key. The ``github`` object's ``remedy``
has the same shape (:mod:`metabrowser.builtin_plugins.github.gh_status`).

A key is added, never renamed or removed, without a new minor release
(``docs/dev-publishing.md#choosing-a-version``), and a reader ignores keys it does not know.
"""

from __future__ import annotations

import os
import platform
import re
import shlex
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final, Literal

from metabrowser import __version__
from metabrowser.build_version import display_version
from metabrowser.cache.free_space import (
    FREE_SPACE_RESERVE_ENV,
    free_space_reserve_bytes,
    size_text,
    volume_free_bytes,
)
from metabrowser.cli.present import (
    MACOS_RELEASES_URL,
    MINIMUM_MACOS_APP_VERSION,
    _minimum_release,
    meets_release,
    read_app_version,
)
from metabrowser.invisible_chars import display_segment
from metabrowser.tool_install import Remedy

if TYPE_CHECKING:
    from metabrowser.cli.present import DoctorOpenIn

type CheckState = Literal["ok", "info", "warning", "problem"]
type MetabInstallMethod = Literal["uv_tool", "pipx", "checkout", "environment"]

# A uv tool environment holds uv's receipt, and a pipx one pipx's metadata, at its prefix.
# A source checkout's environment is a `.venv` beside the `pyproject.toml` that declares
# this project (CHECKOUT_PROJECT). `MetabInstall.of` in the app reads the same files the
# same way, and `tests/test_macos_app_pins.py` holds its names to these.
UV_RECEIPT: Final = "uv-receipt.toml"
PIPX_METADATA: Final = "pipx_metadata.json"
CHECKOUT_VENV: Final = ".venv"
# The line, on its own, with spaces or tabs around `=` and after it; `MetabInstall.
# declaresThisProject` matches the same line.
CHECKOUT_PROJECT: Final = re.compile(r'^name[ \t]*=[ \t]*"metabrowser"[ \t\r]*$', re.MULTILINE)
# A pyproject.toml read for CHECKOUT_PROJECT stops here; this repository's is about 9 KB.
_PYPROJECT_MAX_BYTES: Final = 256 * 1024
# The upgrade of a `metab` below the app's minimum, by how it was installed, with the
# minimum in place of `{minimum}`. The app's own copies, which it shows when no `metab`
# runs, are `MetabInstall` in `apps/macos/Sources/ShellCore/Setup/MetabVersion.swift`, and
# `tests/test_macos_app_pins.py` holds them to these.
METAB_UPGRADE_COMMANDS: Final[dict[MetabInstallMethod, str]] = {
    "uv_tool": "uv tool install metabrowser@latest",
    "pipx": "pipx upgrade metabrowser",
    "checkout": "git pull && make install",
    "environment": "uv tool install metabrowser@latest",
}
METAB_ACCELERATED_UV_COMMAND: Final = (
    "uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'"
)
# The bundle path of the app running `metab --doctor`, which Help > Check Setup… sets
# (`DoctorRun.spec` in apps/macos/Sources/ShellCore/Setup/DoctorReport.swift). The metab
# check compares with that build's minimum, not the app LaunchServices finds first, which
# is the release build when both are installed (DEFAULT_BUNDLE_IDS). The open_in check
# keeps a terminal's lookup, since it says where `--present` in a terminal opens a target.
DOCTOR_APP_ENV: Final = "METABROWSER_DOCTOR_APP"
DOCTOR_DOCUMENTATION: Final = (
    "https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#diagnose-your-setup"
)
# What the app's servers get of the configuration and cache variables, by
# ChildEnvironment's allowlist (apps/macos/Sources/ShellCore/Runtime/ChildEnvironment.swift),
# which tests/test_macos_app_pins.py holds to these two sets; the state directory's, which
# hold only the event log, are passed too. They get none of STORAGE_OVERRIDES.
STORAGE_OVERRIDES: Final = frozenset({"XDG_CONFIG_HOME", "METABROWSER_CACHE_DIR", "XDG_CACHE_HOME"})
# They get LAUNCH_STORAGE_OVERRIDES only as the app was launched with it, by `open --env`,
# as the hand checks launch a development build to keep its recent targets apart, or from
# launchd's environment (`launchctl setenv`). A terminal's `export` reaches no app, so a
# doctor run there cannot tell what the app has, but the doctor the app runs sees the
# app's own, which its servers use too.
LAUNCH_STORAGE_OVERRIDES: Final = frozenset({"METABROWSER_CONFIG_DIR"})


@dataclass(frozen=True, slots=True)
class Check:
    """One setup check's answer, as ``--doctor`` prints it and ``--doctor --json`` serves it."""

    id: str
    title: str
    state: CheckState
    summary: str
    details: tuple[tuple[str, str], ...] = ()
    remedy: Remedy | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "state": self.state,
            "summary": self.summary,
            "details": [{"name": name, "value": value} for name, value in self.details],
            "remedy": self.remedy.to_json() if self.remedy is not None else None,
        }

    def lines(self) -> tuple[str, ...]:
        """The check's text: the state and summary, then each detail, then the fix."""

        lines = [f"{self.id}: {self.state}: {self.summary}"]
        lines.extend(f"  {name}: {value}" for name, value in self.details)
        if self.remedy is not None:
            step = self.remedy.command or self.remedy.url
            lines.append(f"  fix: {self.remedy.text}" + (f" {step}" if step else ""))
        return tuple(lines)

    @property
    def problem(self) -> str | None:
        """The line the report's ``problems`` list holds for a ``problem``."""

        return f"{self.id}: {self.summary}" if self.state == "problem" else None


def _shown(path: str | Path) -> str:
    return display_segment(os.fsencode(path))


def _copyable_command(arguments: Sequence[str]) -> str:
    """Shell-quote paths without sending their invisible characters to a terminal.

    Replacing a control character would silently name a different executable or plugin
    directory. For those paths, keep the diagnostic safe without offering a false command.
    """

    if any(_shown(argument) != argument for argument in arguments):
        return "A path contains invisible characters; rerun from the original launch environment."
    return shlex.join(arguments)


def metab_install() -> tuple[MetabInstallMethod, Path]:
    """How this ``metab`` was installed, and where: the tool environment, or the checkout.

    A uv or pipx tool environment is recognized by its receipt at ``sys.prefix``, before a
    checkout, since ``uv tool install --editable`` makes one of each. A checkout's is a
    ``.venv`` beside the ``pyproject.toml`` that names this project, as the app reads it
    (``MetabInstall.of``), so both name the same step. An editable install into any other
    environment is ``environment`` to both, and its step installs with uv.
    """

    prefix = Path(sys.prefix)
    if (prefix / UV_RECEIPT).is_file():
        return "uv_tool", prefix
    if (prefix / PIPX_METADATA).is_file():
        return "pipx", prefix
    if prefix.name == CHECKOUT_VENV and declares_this_project(prefix.parent / "pyproject.toml"):
        return "checkout", prefix.parent
    return "environment", prefix


def declares_this_project(pyproject: Path) -> bool:
    """Whether *pyproject*, a regular file, names this project (:data:`CHECKOUT_PROJECT`),
    read bounded; a FIFO there would block the read."""

    if not pyproject.is_file():
        return False
    try:
        with pyproject.open("rb") as file:
            head = file.read(_PYPROJECT_MAX_BYTES)
    except OSError:
        return False
    return CHECKOUT_PROJECT.search(head.decode("utf-8", "replace")) is not None


def metab_upgrade_remedy(method: MetabInstallMethod, where: Path, minimum: str) -> Remedy:
    """The step that brings a ``metab`` installed by *method* at *where* to *minimum*."""

    if _minimum_release(minimum) is None:
        return Remedy(
            "Use an app build that declares a complete dotted numeric metab minimum; "
            "consult the setup documentation.",
            url=DOCTOR_DOCUMENTATION,
        )
    command = METAB_UPGRADE_COMMANDS[method].format(minimum=minimum)
    if method == "uv_tool":
        text = "Update the uv tool install:"
    elif method == "pipx":
        text = "Update the pipx install:"
    elif method == "checkout":
        text = f"At the root of the checkout {_shown(where)}:"
    else:
        text = (
            f"This metab is in the Python environment {_shown(where)}; install one with uv, "
            "which the app finds:"
        )
    return Remedy(text, command=command)


def metab_upgrade_command(
    method: MetabInstallMethod,
    where: Path,
    minimum: str,
    *,
    parser: str | None = None,
) -> Remedy:
    """Select the upgrade remedy for *method*, keeping uv's YAML accelerator when active."""

    if parser is None:
        from softschema import yaml_parser_mode

        parser = yaml_parser_mode()
    if method == "uv_tool" and parser == "c-first" and _minimum_release(minimum) is not None:
        return Remedy(
            "Update this uv tool install while keeping its YAML accelerator:",
            command=METAB_ACCELERATED_UV_COMMAND,
        )
    return metab_upgrade_remedy(method, where, minimum)


_INSTALLED_AS: Final[dict[MetabInstallMethod, str]] = {
    "uv_tool": "with uv tool, in",
    "pipx": "with pipx, in",
    "checkout": "from the source checkout",
    "environment": "in the Python environment",
}


def plugins_check(
    plugin_count: int,
    problems: Sequence[str],
    *,
    disabled_count: int = 0,
) -> Check:
    """The plugins and the packaged cache record contracts, each problem a detail."""

    found = "1 plugin" if plugin_count == 1 else f"{plugin_count} plugins"
    base_details: tuple[tuple[str, str], ...] = (
        (("plugins", str(plugin_count)), ("disabled", str(disabled_count)))
        if disabled_count > 0
        else (("plugins", str(plugin_count)),)
    )
    if not problems:
        if disabled_count > 0:
            active = "1 active plugin" if plugin_count == 1 else f"{plugin_count} active plugins"
            summary = (
                f"{active} ({disabled_count} disabled) "
                "and the packaged cache record contracts check out"
            )
        else:
            summary = f"{found} and the packaged cache record contracts check out"
        return Check("plugins", "Plugins", "ok", summary, base_details)
    summary = f"{len(problems)} problem(s) with the {found} or the packaged cache record contracts"
    details = (*base_details, *(("problem", problem) for problem in problems))
    return Check("plugins", "Plugins", "problem", summary, details)


def open_in_check(open_in: DoctorOpenIn, *, config_unreadable: bool) -> Check:
    """Where ``--present`` opens a target, from :func:`~metabrowser.cli.present.doctor_open_in`.

    With *config_unreadable*, the settings it could not read there are details, not
    problems: the ``config`` check reports the directory once.
    """

    section = open_in.section
    value, source = section.get("value"), section.get("source")
    browser = section.get("present_browser")
    details: list[tuple[str, str]] = [
        ("open_in", f"{value} ({source})" if value is not None else "unreadable"),
        ("present_browser", "unreadable" if browser is None else str(browser).lower()),
    ]
    app = section.get("app")
    if not isinstance(app, dict):
        details.append(("app", "not looked for"))
    elif app.get("found"):
        details.append(("app", f"{_shown(str(app.get('bundle_path')))} ({app.get('bundle_id')})"))
    else:
        details.append(("app", f"none ({app.get('code')}): {app.get('reason')}"))
    problems = open_in.problems
    if config_unreadable:
        details.extend(("not read", unread) for unread in open_in.unread)
        problems = tuple(problem for problem in problems if problem not in open_in.unread)
    details.extend(("problem", problem) for problem in problems)
    if problems:
        state: CheckState = "problem"
    elif config_unreadable and open_in.unread:
        state = "warning"
    else:
        state = "ok"
    return Check("open_in", "Opening from a terminal", state, open_in.summary, tuple(details))


def metab_check(
    *,
    app_path: str | None,
    app_minimum: str | None,
    looked_up: bool,
    app_version: str | None = None,
    plugin_dirs: Sequence[Path] = (),
) -> Check:
    """This ``metab``: its version, where it runs from, and the app's compatibility if known.

    *looked_up* says whether ``open_in`` looked for the app, which it does unless the
    preference is ``browser``; *app_path* is the app bundle being checked, *app_minimum*
    the oldest ``metab`` that app names, and *app_version* its
    ``CFBundleShortVersionString`` if present.
    """

    from softschema import yaml_parser_mode

    from metabrowser.frontmatter_yaml import yaml_parser_mode as metabrowser_yaml_parser_mode

    method, where = metab_install()
    metab_parser = metabrowser_yaml_parser_mode()
    parser = yaml_parser_mode()
    executable = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] else sys.executable
    invocation = [executable]
    main_module = sys.modules.get("__main__")
    spec = main_module.__spec__ if main_module is not None else None
    if spec is not None and spec.name in {
        "metabrowser.server",
        "metabrowser.cli.app",
        "metabrowser.cli.entrypoint",
    }:
        # A module entry uses its source file as argv[0], which is not a console script.
        invocation = [sys.executable, "-m", spec.name]
    softschema_parser_detail = (
        f"pure (on CPython+GIL, install accelerator with: {METAB_ACCELERATED_UV_COMMAND})"
        if parser == "pure"
        else parser
    )
    details: list[tuple[str, str]] = [
        ("version", display_version(__version__)),
        ("executable", _shown(invocation[0])),
        ("python", f"{platform.python_version()} at {_shown(sys.executable)}"),
        ("Metabrowser YAML parser", metab_parser),
        ("SoftSchema YAML parser", softschema_parser_detail),
        ("installed", f"{_INSTALLED_AS[method]} {_shown(where)}"),
    ]
    summary = f"metab {__version__}"
    state: CheckState = "ok"
    remedy: Remedy | None = None
    valid_minimum = app_minimum is not None and _minimum_release(app_minimum) is not None
    if app_path is not None and app_minimum is not None:
        if not valid_minimum:
            state = "warning"
            summary = "the app declares an invalid minimum metab release"
            details.append(("app", f"{_shown(app_path)} declares an invalid minimum metab release"))
            remedy = metab_upgrade_remedy(method, where, app_minimum)
        else:
            details.append(("app", f"{_shown(app_path)} runs metab {app_minimum} or later"))
            meets = meets_release(__version__, app_minimum)
            if meets is None:
                state = "warning"
                summary = f"cannot compare metab {__version__} with the app's minimum {app_minimum}"
                details.append(
                    ("if unresolved", "the app cannot verify that this metab meets its minimum")
                )
                remedy = metab_upgrade_remedy(method, where, app_minimum)
            elif not meets:
                state = "warning"
                summary = (
                    f"metab {__version__} is older than {app_minimum}, the oldest the app at "
                    f"{_shown(app_path)} runs"
                )
                details.append(
                    (
                        "if unresolved",
                        "the app refuses to start servers with this metab; terminal commands "
                        "remain usable subject to the other checks",
                    )
                )
                remedy = metab_upgrade_command(method, where, app_minimum, parser=parser)
            else:
                summary = f"metab {__version__}, which the app runs"
    elif app_path is not None:
        details.append(("app", f"{_shown(app_path)} names no minimum metab"))
    elif looked_up:
        details.append(("app", "none that takes a target"))
    else:
        details.append(("app", "not looked for"))
    if app_path is not None and app_version is not None:
        shown_version = _shown(app_version)
        details.append(
            ("app version", f"{shown_version} (needs {MINIMUM_MACOS_APP_VERSION} or later)")
        )
        app_meets = meets_release(app_version, MINIMUM_MACOS_APP_VERSION)
        if app_meets is False:
            app_message = (
                f"Metabrowser.app {shown_version} is older than {MINIMUM_MACOS_APP_VERSION}, "
                f"the oldest macOS app compatible with metab {__version__}"
            )
            if state == "ok":
                state = "warning"
                summary = app_message
                details.append(
                    (
                        "if unresolved",
                        "metab open refuses to hand targets to this app build and falls back "
                        "to a browser under open_in auto",
                    )
                )
                remedy = Remedy(
                    f"Download Metabrowser.app {MINIMUM_MACOS_APP_VERSION} or later from "
                    "GitHub Releases.",
                    url=MACOS_RELEASES_URL,
                )
            else:
                details.append(
                    ("app compatibility", f"{app_message}; update from {MACOS_RELEASES_URL}")
                )
        elif app_meets is None:
            app_message = (
                f"cannot compare Metabrowser.app version {shown_version} with "
                f"{MINIMUM_MACOS_APP_VERSION}, the oldest macOS app compatible with "
                f"metab {__version__}"
            )
            if state == "ok":
                state = "warning"
                summary = app_message
                details.append(
                    (
                        "if unresolved",
                        "metab open refuses to hand targets to an app build whose version it "
                        "cannot verify",
                    )
                )
                remedy = Remedy(
                    f"Download Metabrowser.app {MINIMUM_MACOS_APP_VERSION} or later from "
                    "GitHub Releases.",
                    url=MACOS_RELEASES_URL,
                )
            else:
                details.append(
                    ("app compatibility", f"{app_message}; update from {MACOS_RELEASES_URL}")
                )
    rerun = [*invocation, "doctor", "--json"]
    for directory in plugin_dirs:
        rerun.extend(("--plugins-dir", str(directory)))
    details.extend(
        (
            (
                "version policy",
                "checks the app's declared minimum when known and tool capability/security floors; does not query the latest release",
            ),
            (
                "GitHub capabilities",
                "missing, old, or signed-out gh prevents opening uncached pull requests; "
                "local folders and cached pull requests remain usable subject to the Git and "
                "cache checks; missing_scope limits uncached access to public repositories",
            ),
            (
                "scope",
                "this process's effective configuration and executables; rerun in the same "
                "launch environment after a fix, or use the app's Check Setup for its servers",
            ),
            (
                "exit status",
                "0 allows warnings about affected capabilities; 1 means at least one reported "
                "problem; inspect its check for the affected operation and fix, and inspect "
                "the GitHub state",
            ),
            ("rerun", _copyable_command(rerun)),
            ("help", _copyable_command([*invocation, "--help"])),
            ("documentation", DOCTOR_DOCUMENTATION),
            (
                "agent handoff",
                "share this JSON report with the failing command and its error; built-in "
                "structured details omit token values and arbitrary configuration values, "
                "but paths, accounts, plugin/discovery diagnostics and other text may contain "
                "private data; review the complete report before sharing",
            ),
        )
    )
    return Check("metab", "metab", state, summary, tuple(details), remedy)


def git_check() -> Check:
    """The ``git`` on ``PATH``: where it is, its version, and each thing that version does.

    The floors are the cloning floor, a partial clone's, and the release that reads file
    ages on a Git revision. A detail line says whether file ages are available, since that
    is the one a person upgrades Git for without anything else failing.
    """

    from metabrowser.checkout_revisions import (
        PARTIAL_CLONE_GIT_MINIMUM,
        partial_clone_version_label,
    )
    from metabrowser.git.file_ages import file_ages_availability, file_ages_version_label
    from metabrowser.git.process import (
        acquisition_allowed,
        detect_git_version,
        git_executable,
        git_upgrade_remedy,
        required_acquisition_version_label,
    )

    executable = git_executable()
    if executable is None:
        return Check(
            "git",
            "Git",
            "warning",
            "no git on PATH, so metab clones no Git source, shows no branch or tag of a "
            "checkout, and dates no file of a Git revision",
            (
                ("executable", "not found on PATH"),
                ("cloning and fetching", "unavailable without Git"),
                ("partial-clone revisions", "unavailable without Git"),
                ("file ages", "unavailable without Git"),
                ("unaffected", "browsing local folders needs no Git"),
                ("documentation", DOCTOR_DOCUMENTATION),
            ),
            git_upgrade_remedy(None),
        )
    version, line = detect_git_version()
    ages = file_ages_availability()
    ages_detail = (
        "available"
        if ages.available
        else f"needs Git {file_ages_version_label()} or newer, so a Git revision shows no By age"
    )
    details = (
        ("executable", _shown(executable)),
        ("version", line or "unknown"),
        ("file ages", ages_detail),
        (
            "cloning and fetching",
            "available; meets the security floor"
            if acquisition_allowed(version)
            else f"unavailable; needs Git {required_acquisition_version_label()} "
            "with the required security patches",
        ),
        (
            "partial-clone revisions",
            "available; meets the security and partial-clone floors"
            if acquisition_allowed(version)
            and version is not None
            and version >= PARTIAL_CLONE_GIT_MINIMUM
            else f"unavailable; needs the security floor and Git {partial_clone_version_label()}",
        ),
        ("unaffected", "browsing local folders and their filesystem times needs no Git"),
        (
            "after upgrading",
            "ensure the intended git is on PATH, then rerun Doctor; the executable above "
            "is the one this process uses",
        ),
        ("documentation", DOCTOR_DOCUMENTATION),
    )
    if version is None:
        summary = f"git at {_shown(executable)} did not name a version metab can read"
    elif not acquisition_allowed(version):
        summary = (
            f"{line} is below the floor for cloning, {required_acquisition_version_label()}, "
            "so metab clones no Git source and shows no branch or tag of a checkout"
        )
    elif version < PARTIAL_CLONE_GIT_MINIMUM:
        summary = (
            f"{line} shows no branch or tag of a partial clone, which needs "
            f"{partial_clone_version_label()}"
        )
    elif not ages.available:
        summary = ages.hint or "file ages on Git revisions are unavailable"
    else:
        return Check("git", "Git", "ok", f"{line}, which meets every floor", details)
    return Check("git", "Git", "warning", summary, details, git_upgrade_remedy(executable))


def _directory_source(override: str, xdg: str) -> str:
    if override in os.environ:
        return override
    if xdg in os.environ:
        return xdg
    return "default"


def _servers_directory(
    directory: Path, source: str, app_path: str | None, *, cache: bool, from_app: bool = False
) -> str | None:
    """The directory the app's servers use instead of *directory*, when they differ.

    The app gives its servers none of :data:`STORAGE_OVERRIDES`, and of
    :data:`LAUNCH_STORAGE_OVERRIDES` only what the app was launched with, which a
    terminal's ``export`` does not reach. So an override set where this ``metab`` runs,
    with an app to compare, names a directory they do not read, as far as a terminal can
    tell, unless the app runs this doctor (*from_app*): then what it sees of those is the
    app's own, which its servers read too.
    """

    from metabrowser.cache.mount_locality import resolve_cache_location
    from metabrowser.home import StorageDirectoryError, configuration_directory

    if source == "default" or app_path is None:
        return None
    dropped = STORAGE_OVERRIDES if from_app else STORAGE_OVERRIDES | LAUNCH_STORAGE_OVERRIDES
    environ = {name: value for name, value in os.environ.items() if name not in dropped}
    try:
        theirs = (
            resolve_cache_location(environ, emit_warning=False).active.path
            if cache
            else configuration_directory(environ)
        )
    except StorageDirectoryError:
        return None
    return None if theirs == directory else _shown(theirs)


def _not_creatable(directory: Path) -> str | None:
    """Why *directory*, which does not exist, cannot be created: its nearest existing
    parent is not a directory this user may write. ``None`` when it can be."""

    parent = directory.parent
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    if not parent.is_dir():
        return f"{_shown(parent)} is not a directory"
    if not os.access(parent, os.W_OK | os.X_OK):
        return f"{_shown(parent)} is not writable by this user"
    return None


def _create_remedy(override: str) -> Remedy:
    return Remedy(
        f"Create it with mode 700 yourself, or set {override} to a private directory you own."
    )


def _directory_remedy(override: str, source: str) -> Remedy:
    variable = override if source == "default" else source
    separation = (
        "Set METABROWSER_CACHE_DIR and METABROWSER_CONFIG_DIR to separate, "
        "non-overlapping directories. "
        if override != "METABROWSER_STATE_DIR"
        else ""
    )
    return Remedy(
        f"Unset {variable} to use its default, or set it to a nonempty absolute path "
        f"without '..' components. {separation}"
        "Change the environment that launches metab; relaunch the app if applicable, "
        "then rerun Doctor."
    )


def _access_remedy(override: str) -> Remedy:
    return Remedy(
        "Correct the storage ownership, permissions, or path problem above, "
        f"or set {override} to a private absolute directory you own. "
        "Change the environment that launches metab; relaunch the app if applicable, "
        "then rerun Doctor."
    )


def config_check(*, app_path: str | None = None, from_app: bool = False) -> Check:
    """The configuration directory: where, whether it is private, and its ``config.yml``.

    *app_path* is the app ``open_in`` found, or the app running this doctor (*from_app*),
    whose servers get an override only as :func:`_servers_directory` says.
    """

    from metabrowser.cache.compatibility import stores_at, versioned_store
    from metabrowser.cache.layout import (
        ConfigurationError,
        ConfigurationIOError,
        FutureLayoutFormatError,
        read_config,
    )
    from metabrowser.config_file import CONFIG_RECORD
    from metabrowser.home import (
        PrivateStorageError,
        StorageDirectoryError,
        configuration_directory,
        validate_private_home,
    )

    heading = "Configuration"
    source = _directory_source("METABROWSER_CONFIG_DIR", "XDG_CONFIG_HOME")
    try:
        directory = configuration_directory()
    except StorageDirectoryError as exc:
        return Check(
            "config",
            heading,
            "problem",
            str(exc),
            (("source", source),),
            _directory_remedy("METABROWSER_CONFIG_DIR", source),
        )
    details: list[tuple[str, str]] = [("directory", _shown(directory)), ("source", source)]
    try:
        validate_private_home(directory)
    except FileNotFoundError:
        details.append((CONFIG_RECORD, "none"))
        blocked = _not_creatable(directory)
        if blocked is not None:
            return Check(
                "config",
                heading,
                "problem",
                f"the configuration directory does not exist, and metab cannot create it: "
                f"{blocked}",
                tuple(details),
                _create_remedy("METABROWSER_CONFIG_DIR"),
            )
        return _overridden(
            Check(
                "config",
                heading,
                "ok",
                "the configuration directory is not created yet; metab creates it when it "
                "first saves a setting",
                tuple(details),
            ),
            _servers_directory(directory, source, app_path, cache=False, from_app=from_app),
        )
    except (PrivateStorageError, StorageDirectoryError) as exc:
        return Check(
            "config",
            heading,
            "problem",
            str(exc),
            tuple(details),
            _access_remedy("METABROWSER_CONFIG_DIR"),
        )
    except OSError as exc:
        why = exc.strerror or "it cannot be read"
        summary = f"the configuration directory cannot be read ({why})"
        return Check(
            "config",
            heading,
            "problem",
            summary,
            tuple(details),
            _access_remedy("METABROWSER_CONFIG_DIR"),
        )
    try:
        config = read_config(directory, shared="keep")
    except FutureLayoutFormatError as exc:
        return Check(
            "config",
            heading,
            "problem",
            str(exc),
            tuple(details),
            Remedy(versioned_store("config").remedy()),
        )
    except ConfigurationIOError as exc:
        details.append((CONFIG_RECORD, "unreadable"))
        return Check(
            "config",
            heading,
            "problem",
            f"{CONFIG_RECORD} cannot be read: {exc}",
            tuple(details),
            _access_remedy("METABROWSER_CONFIG_DIR"),
        )
    except ConfigurationError as exc:
        details.append((CONFIG_RECORD, "unreadable"))
        return Check(
            "config",
            heading,
            "problem",
            f"{CONFIG_RECORD} cannot be read: {exc}",
            tuple(details),
            Remedy(f"Move {_shown(directory / CONFIG_RECORD)} aside; metab writes a fresh one."),
        )
    details.append((CONFIG_RECORD, "none" if config is None else "read"))
    if config is not None:
        # Extra user fields are permissive and can hold private notes. Only validated
        # storage metadata belongs in a report intended for an agent handoff.
        details.extend((("format", config.format), ("written by", config.written_by)))
    for store in stores_at("config"):
        if store.id == "config":
            continue
        verdict = store.check(directory, None)
        if verdict is not None and verdict.status == "newer":
            details.append((store.relative_path(None), verdict.found_version or "newer"))
            return Check(
                "config",
                heading,
                "problem",
                verdict.message,
                tuple(details),
                Remedy(store.remedy()),
            )
    return _overridden(
        Check("config", heading, "ok", "the configuration directory is private", tuple(details)),
        _servers_directory(directory, source, app_path, cache=False, from_app=from_app),
    )


def _overridden(check: Check, servers: str | None) -> Check:
    """*check*, an ``ok`` one, as a warning when the app's servers use *servers* instead."""

    if servers is None:
        return check
    source = dict(check.details).get("source", "an override")
    return Check(
        check.id,
        check.title,
        "warning",
        f"{source} names this directory, but the app's servers get no {source} from a terminal "
        f"and use {servers}, so what metab records here in a terminal the app does not see",
        (*check.details, ("app's servers", servers)),
        Remedy(f"Unset {source} in the terminal, or open targets from the app."),
    )


_CACHE_SCAN_DEADLINE_S: Final = 3.0
_MAX_INCOMPATIBLE_SHOWN: Final = 10


def _incompatible_cache_sources(
    directory: Path,
) -> tuple[list[tuple[str, str, str, str]], str | None, int]:
    """Read-only compatibility scan of ``<directory>/sources/*`` stores.

    Returns ``(incompatible, scan_error, skipped_count)`` where *scan_error* is non-``None``
    when the directory listing itself could not be completed (never treating unreadable or
    over-limit directories as clean).
    """

    from metabrowser.cache.compatibility import stores_at
    from metabrowser.cache.identity import is_slug
    from metabrowser.cache.listing import ListingLimitError, list_private_directory
    from metabrowser.cache.paths import SOURCES
    from metabrowser.cache.projection import MAX_DIRECTORY_ENTRIES
    from metabrowser.home import PrivateStorageError

    source_stores = stores_at("cache_source")
    if not source_stores:
        return [], None, 0
    try:
        names = list_private_directory(
            directory, SOURCES, max_entries=MAX_DIRECTORY_ENTRIES, shared="keep"
        )
    except FileNotFoundError:
        return [], None, 0
    except (ListingLimitError, PrivateStorageError, OSError) as exc:
        return [], str(exc), 0
    deadline = time.monotonic() + _CACHE_SCAN_DEADLINE_S
    found: list[tuple[str, str, str, str]] = []
    skipped = 0
    slugs = [slug for slug in sorted(names) if is_slug(slug)]
    for index, slug in enumerate(slugs):
        if time.monotonic() >= deadline:
            skipped = len(slugs) - index
            break
        for store in source_stores:
            verdict = store.check(directory, slug)
            if verdict is not None and verdict.status in ("newer", "unknown"):
                found.append((slug, store.relative_path(slug), verdict.status, verdict.message))
    return found, None, skipped


def cache_check(*, app_path: str | None = None) -> Check:
    """The cache directory's privacy, write access, format, and free space.

    *app_path* is the app ``open_in`` found, whose servers get none of the overrides.
    """

    from metabrowser.cache.compatibility import versioned_store
    from metabrowser.cache.layout import FutureLayoutFormatError, LayoutError, check_layout_format
    from metabrowser.cache.mount_locality import resolve_cache_location
    from metabrowser.home import (
        PrivateStorageError,
        StorageDirectoryError,
        private_directory_is_writable,
        validate_private_home,
        validate_storage_separation,
    )

    heading = "Cache"
    source = _directory_source("METABROWSER_CACHE_DIR", "XDG_CACHE_HOME")
    try:
        resolved = resolve_cache_location(emit_warning=False)
        directory = resolved.active.path
        validate_storage_separation(directory)
    except StorageDirectoryError as exc:
        return Check(
            "cache",
            heading,
            "problem",
            str(exc),
            (("source", source),),
            _directory_remedy("METABROWSER_CACHE_DIR", source),
        )
    reported_source = f"auto-relocated ({source})" if resolved.relocated else source
    details: list[tuple[str, str]] = [
        ("directory", _shown(directory)),
        ("source", reported_source),
    ]
    free = volume_free_bytes(directory)
    if free is not None:
        details.append(("free space", size_text(free)))
    try:
        validate_private_home(directory)
        check_layout_format(directory)
        writable = private_directory_is_writable(directory, "")
    except FileNotFoundError:
        blocked = _not_creatable(directory)
        if blocked is not None:
            summary = f"the cache directory does not exist, and metab cannot create it: {blocked}"
            remedy = _create_remedy("METABROWSER_CACHE_DIR")
            return Check("cache", heading, "problem", summary, tuple(details), remedy)
        summary = "the cache directory is not created yet; metab creates it on first use"
        return _cache_space(
            _overridden(
                Check("cache", heading, "ok", summary, tuple(details)),
                None
                if resolved.relocated
                else _servers_directory(directory, source, app_path, cache=True),
            ),
            free,
        )
    except FutureLayoutFormatError as exc:
        return Check(
            "cache",
            heading,
            "problem",
            str(exc),
            tuple(details),
            Remedy(versioned_store("layout").remedy()),
        )
    except (
        LayoutError,
        PrivateStorageError,
        StorageDirectoryError,
    ) as exc:
        return Check(
            "cache",
            heading,
            "problem",
            str(exc),
            tuple(details),
            _access_remedy("METABROWSER_CACHE_DIR"),
        )
    except OSError as exc:
        why = exc.strerror or "it cannot be read"
        summary = f"the cache directory cannot be read ({why})"
        return Check(
            "cache",
            heading,
            "problem",
            summary,
            tuple(details),
            _access_remedy("METABROWSER_CACHE_DIR"),
        )
    if not writable:
        return Check(
            "cache",
            heading,
            "problem",
            "the cache directory is not writable, so metab can keep no record or clone",
            tuple(details),
            Remedy(
                "Make it writable by you, or set METABROWSER_CACHE_DIR to a private "
                "directory you own."
            ),
        )
    incompatible, scan_error, skipped_sources = _incompatible_cache_sources(directory)
    if incompatible:
        shown = incompatible[:_MAX_INCOMPATIBLE_SHOWN]
        details.extend(
            (f"{slug}/{rel}", f"{status}: {message}") for slug, rel, status, message in shown
        )
        if len(incompatible) > _MAX_INCOMPATIBLE_SHOWN:
            details.append(("more", f"{len(incompatible) - _MAX_INCOMPATIBLE_SHOWN} more"))
        if skipped_sources:
            details.append(("unscanned", f"{skipped_sources} source(s) skipped after timeout"))
        slugs = sorted({slug for slug, _, _, _ in incompatible})
        shown_slugs = slugs[:_MAX_INCOMPATIBLE_SHOWN]
        suffix = (
            f", and {len(slugs) - _MAX_INCOMPATIBLE_SHOWN} more"
            if len(slugs) > _MAX_INCOMPATIBLE_SHOWN
            else ""
        )
        base_remedy = versioned_store("pull_catalog").remedy()
        summary = f"{len(incompatible)} cached source store(s) cannot be read by this release"
        return Check(
            "cache",
            heading,
            "problem",
            summary,
            tuple(details),
            Remedy(f"{base_remedy} Affected: {', '.join(shown_slugs)}{suffix}."),
        )
    if scan_error is not None:
        details.append(("sources scan", scan_error))
        return Check(
            "cache",
            heading,
            "warning",
            f"the cache directory is writable, but saved sources could not be scanned: {scan_error}",
            tuple(details),
        )
    if skipped_sources:
        details.append(("unscanned", f"{skipped_sources} source(s) skipped after timeout"))
        return Check(
            "cache",
            heading,
            "warning",
            f"the cache directory is writable, but {skipped_sources} saved source(s) were not scanned in time",
            tuple(details),
        )
    summary = "the cache directory is private and writable"
    return _cache_space(
        _overridden(
            Check("cache", heading, "ok", summary, tuple(details)),
            None
            if resolved.relocated
            else _servers_directory(directory, source, app_path, cache=True),
        ),
        free,
    )


def cache_filesystem_check() -> Check:
    """Backing mount, filesystem type, and SQLite WAL safety of the cache directory.

    Completely read-only: never creates or modifies cache directories. Reports ``ok`` on
    a local SQLite-WAL-safe filesystem, ``warning`` when a non-local default or
    ``XDG_CACHE_HOME`` cache was auto-relocated to local storage (naming both original
    and active directories with reconfiguration advice), and ``problem`` whenever the
    active cache filesystem is unsupported or cannot be verified for SQLite WAL.
    """

    from metabrowser.cache.mount_locality import (
        CACHE_FILESYSTEM_REMEDY,
        RELOCATED_CACHE_REMEDY,
        resolve_cache_location,
    )
    from metabrowser.home import StorageDirectoryError

    heading = "Cache filesystem"
    source = _directory_source("METABROWSER_CACHE_DIR", "XDG_CACHE_HOME")
    try:
        resolved = resolve_cache_location(emit_warning=False)
    except StorageDirectoryError as exc:
        return Check(
            "cache_filesystem",
            heading,
            "warning",
            f"the cache directory does not resolve: {exc}",
        )

    active = resolved.active
    configured = resolved.configured
    mount_text = _shown(active.mount_point) if active.mount_point is not None else "unknown"
    fs_text = _shown(active.fs_type) if active.fs_type is not None else "unknown"

    if active.sqlite_wal_safe and active.relocated_from is None:
        return Check(
            "cache_filesystem",
            heading,
            "ok",
            "local filesystem supports SQLite WAL",
            (
                ("directory", _shown(active.resolved_path)),
                ("mount point", mount_text),
                ("filesystem", fs_text),
                ("sqlite wal", f"safe ({active.classification})"),
            ),
        )

    if active.sqlite_wal_safe and active.relocated_from is not None:
        orig_fs = (
            _shown(configured.fs_type)
            if configured.fs_type is not None
            else configured.classification
        )
        orig_mount = (
            _shown(configured.mount_point) if configured.mount_point is not None else "unknown"
        )
        origin_label = "XDG_CACHE_HOME cache" if source == "XDG_CACHE_HOME" else "default cache"
        return Check(
            "cache_filesystem",
            heading,
            "warning",
            f"{origin_label} on {orig_fs} auto-relocated to local storage",
            (
                ("original directory", _shown(active.relocated_from)),
                ("original filesystem", f"{orig_fs} on {orig_mount}"),
                ("active directory", _shown(active.resolved_path)),
                ("mount point", mount_text),
                ("filesystem", fs_text),
                ("sqlite wal", f"safe after relocation ({active.classification})"),
            ),
            Remedy(active.remedy or RELOCATED_CACHE_REMEDY),
        )

    # Unsupported or unverifiable filesystem: always fail closed as problem so Doctor's
    # exit status matches require_sqlite_wal_safe().
    if active.fs_type is not None:
        summary = f"cache filesystem ({fs_text}) does not support SQLite WAL"
    else:
        summary = "could not verify that the cache filesystem supports SQLite WAL"
    return Check(
        "cache_filesystem",
        heading,
        "problem",
        summary,
        (
            ("directory", _shown(active.resolved_path)),
            ("mount point", mount_text),
            ("filesystem", fs_text),
            ("sqlite wal", f"unsupported ({active.classification})"),
            ("reason", _shown(active.reason)),
        ),
        Remedy(active.remedy or CACHE_FILESYSTEM_REMEDY),
    )


def _font_size_text(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def fonts_check() -> Check:
    """Curated fontset cache health (`kpress`, `public`, `hanken`, `hyperlegible`, `noto`, `plex`) and edited YAML validity.

    Worst state is ``warning``: offline or uncached setups never fail ``metab doctor``,
    because Metabrowser falls back cleanly to platform system fonts until ``metab font
    pull --all`` runs. Never opens a network connection.
    """

    from metabrowser.cache.mount_locality import resolve_cache_location
    from metabrowser.fonts import FontsetRegistry, font_cache_root
    from metabrowser.home import StorageDirectoryError

    heading = "Fonts"
    try:
        cache_dir = resolve_cache_location(emit_warning=False).active.path
    except StorageDirectoryError as exc:
        return Check(
            "fonts",
            heading,
            "warning",
            f"the cache directory, which holds local fonts, does not resolve: {exc}",
        )

    fonts_root = font_cache_root(cache_dir)
    registry = FontsetRegistry(cache_root=cache_dir)
    entries = registry.list_entries()
    details: list[tuple[str, str]] = [("directory", _shown(fonts_root))]
    for entry in entries:
        if entry.status == "system":
            details.append((entry.id, "system (zero network)"))
        elif entry.status == "cached":
            suffix = ", edited" if entry.edited else ""
            details.append((entry.id, f"cached ({_font_size_text(entry.cached_bytes)}{suffix})"))
        elif entry.status == "stale":
            details.append((entry.id, "stale (font URLs changed since last pull)"))
        elif entry.status == "invalid":
            reason = entry.errors[0] if entry.errors else "validation failed"
            details.append((entry.id, f"invalid: {reason}"))
        else:
            details.append((entry.id, "not cached"))

    invalid = [entry for entry in entries if entry.status == "invalid"]
    if invalid:
        names = ", ".join(entry.id for entry in invalid)
        return Check(
            "fonts",
            heading,
            "warning",
            f"{len(invalid)} edited fontset(s) have validation errors ({names}); "
            "using built-in fallback until fixed or reset",
            tuple(details),
            Remedy(
                "Validate the edited YAML or reset to built-in defaults:",
                command=f"metab font validate {invalid[0].id}",
            ),
        )

    stale = [entry for entry in entries if entry.status == "stale"]
    if stale:
        names = ", ".join(entry.id for entry in stale)
        return Check(
            "fonts",
            heading,
            "warning",
            f"fontset cache is stale after URL edits ({names}); re-pull to refresh blobs",
            tuple(details),
            Remedy(
                "Refresh cached font blobs for edited fontsets:",
                command="metab font pull --all",
            ),
        )

    missing_custom = [
        entry for entry in entries if not entry.builtin and entry.status == "not_cached"
    ]
    if missing_custom:
        names = ", ".join(entry.id for entry in missing_custom)
        return Check(
            "fonts",
            heading,
            "warning",
            f"custom fontset(s) are not yet cached locally ({names})",
            tuple(details),
            Remedy(
                "Download fontsets into the local cache:",
                command="metab font pull --all",
            ),
        )

    cached_builtins = [entry.id for entry in entries if entry.builtin and entry.status == "cached"]
    uncached_builtins = [
        entry.id for entry in entries if entry.builtin and entry.status == "not_cached"
    ]
    if not uncached_builtins:
        return Check(
            "fonts",
            heading,
            "ok",
            f"curated fontsets are cached locally ({', '.join(cached_builtins)})",
            tuple(details),
        )
    if cached_builtins:
        return Check(
            "fonts",
            heading,
            "ok",
            f"cached locally: {', '.join(cached_builtins)}; "
            f"pull {', '.join(uncached_builtins)} any time with metab font pull --all",
            tuple(details),
        )
    return Check(
        "fonts",
        heading,
        "ok",
        "no cached fontsets yet; run metab font pull --all to cache curated fontsets locally",
        tuple(details),
    )


def event_log_check() -> Check:
    """The event log: what this environment's policy allows and what saved storage exists.

    An environment that turns it off is a warning, since no latency or failure is then
    recorded by servers launched with it. So is a state directory that cannot hold it.
    Doctor reads only the environment of the process that runs it and saved storage on
    disk; it never claims a live server is currently recording. A server in a folder
    inside the events directory suppresses event logging whatever the environment says,
    which a detail states and the page's Details names when it happens
    (:func:`metabrowser.event_log.off_reason`).
    """

    from metabrowser import event_log
    from metabrowser.home import StorageDirectoryError

    heading = "Event log"
    source = _directory_source("METABROWSER_STATE_DIR", "XDG_STATE_HOME")
    try:
        _, directory = event_log.log_directory()
    except StorageDirectoryError as exc:
        summary = f"the state directory, which holds the event log, does not resolve: {exc}"
        return Check(
            "event_log",
            heading,
            "warning",
            summary,
            (("source", source),),
            _directory_remedy("METABROWSER_STATE_DIR", source),
        )
    health = event_log.health()
    details: list[tuple[str, str]] = [
        ("directory", _shown(directory)),
        ("source", source),
        ("policy", f"{health.policy} ({health.policy_source})"),
    ]
    if health.policy == "disabled":
        if directory.is_dir():
            try:
                segments = len(event_log.list_files(directory))
                details.append(("segments", str(segments)))
            except OSError:
                pass
        details.append(
            (
                "scope",
                "this process's environment and saved storage; does not observe a running server",
            )
        )
        return Check(
            "event_log",
            heading,
            "warning",
            f"{event_log.ENABLE_ENV} disables structured event logging in this environment; "
            "Doctor does not observe running servers",
            tuple(details),
            Remedy(f"Unset {event_log.ENABLE_ENV}, or set it to 1, then restart the server."),
        )
    details.append(
        (
            "not recorded",
            "a server whose folder is the events directory or inside it suppresses event "
            "logging so browsing the log does not change it; an ancestor folder suppresses "
            "only requests for the log's own files",
        )
    )
    if directory.is_dir():
        try:
            segments = len(event_log.list_files(directory))
            details.append(("segments", str(segments)))
        except OSError:
            pass
        details.append(
            (
                "scope",
                "this process's environment and saved storage; does not observe a running server",
            )
        )
        return Check(
            "event_log",
            heading,
            "ok",
            "this environment allows event logging and saved storage exists here; "
            "Doctor does not check whether a live server is recording",
            tuple(details),
        )
    blocked = _not_creatable(directory)
    if blocked is not None:
        details.append(
            (
                "scope",
                "this process's environment and saved storage; does not observe a running server",
            )
        )
        summary = f"the event log's directory does not exist, and metab cannot create it: {blocked}"
        return Check(
            "event_log",
            heading,
            "warning",
            summary,
            tuple(details),
            Remedy(
                "Create the state directory with mode 700 yourself, or set "
                "METABROWSER_STATE_DIR to a private directory you own."
            ),
        )
    details.append(
        (
            "scope",
            "this process's environment and saved storage; does not observe a running server",
        )
    )
    summary = "this environment allows event logging; no saved event-log directory exists yet"
    return Check("event_log", heading, "ok", summary, tuple(details))


def _cache_space(check: Check, free: int | None) -> Check:
    """*check* as a warning when its volume has less free than the reserve a first clone
    leaves (:func:`~metabrowser.cache.free_space.free_space_reserve_bytes`), so that every
    first clone is refused but one that borrows a checkout's objects, which is not checked
    (:func:`~metabrowser.cache.acquire.acquire_source`)."""

    reserve = free_space_reserve_bytes()
    if free is None or free >= reserve or check.state != "ok":
        return check
    return Check(
        check.id,
        check.title,
        "warning",
        f"the cache's volume has {size_text(free, 'down')} free, less than the "
        f"{size_text(reserve, 'up')} a first clone leaves free, so metab refuses every first clone "
        "that does not borrow from a checkout",
        check.details,
        Remedy(
            "Free space on the volume, set METABROWSER_CACHE_DIR to one with more, or "
            f"lower {FREE_SPACE_RESERVE_ENV}."
        ),
    )


def running_app() -> tuple[str, str | None] | None:
    """The app :data:`DOCTOR_APP_ENV` names and the oldest ``metab`` it runs, or ``None``
    when the variable is unset or names no bundle with an ``Info.plist``."""

    from metabrowser.cli.present import MINIMUM_METAB_KEY, read_info_plist

    named = os.environ.get(DOCTOR_APP_ENV, "")
    if not named or not os.path.isabs(named):
        return None
    info = read_info_plist(Path(named))
    if info is None:
        return None
    declared = info.get(MINIMUM_METAB_KEY)
    return named, declared if isinstance(declared, str) and declared else None


def skill_check() -> Check:
    """Advisory check for installed `metabrowser` agent skill directories.

    Inspects `~/.agents/skills/metabrowser`, `./.agents/skills/metabrowser`, and any
    independent copy-fallback installations at `~/.claude/skills/metabrowser` or
    `./.claude/skills/metabrowser` (deduplicating symlinks that resolve to a primary
    installation). Emits a calm ``info`` check with install guidance when no managed
    skill is installed (without changing exit status or raising attention warnings).
    Never modifies files or opens a network connection.
    """

    from metabrowser.cli.skill import skill_status
    from metabrowser.errors import CLIError

    try:
        report = skill_status()
    except CLIError as exc:
        return Check(
            "skill",
            "Agent skill",
            "info",
            f"Could not inspect agent skill status ({exc}).",
            (),
            Remedy("Check installed agent skill status:", command="metab skill status"),
        )

    seen_paths: set[Path] = set()
    installed = []
    unmanaged = []
    for loc in report.locations:
        if loc.status == "unmanaged":
            unmanaged.append(loc)
            continue
        if loc.status not in {"current", "outdated", "modified"}:
            continue
        try:
            resolved_loc = loc.path.resolve()
        except OSError:
            resolved_loc = loc.path
        if resolved_loc in seen_paths:
            continue
        seen_paths.add(resolved_loc)
        installed.append(loc)
    if not installed:
        if unmanaged:
            unmanaged_details = tuple(
                (
                    loc.scope,
                    f"unmanaged: {_shown(loc.path)}" + (f" [{loc.detail}]" if loc.detail else ""),
                )
                for loc in unmanaged
            )
            return Check(
                "skill",
                "Agent skill",
                "info",
                "No managed agent skill installed (unmanaged skill directory present).",
                unmanaged_details,
                Remedy(
                    "Inspect existing skill paths before installing:", command="metab skill status"
                ),
            )
        return Check(
            "skill",
            "Agent skill",
            "info",
            "No managed agent skill installed.",
            (),
            Remedy(
                "Install the bundled agent skill globally:",
                command="metab skill install --global",
            ),
        )

    details: list[tuple[str, str]] = [
        ("bundled", f"{report.version} ({report.bundled_digest[:12]})"),
    ]
    for loc in installed:
        suffix = f" ({loc.installed_digest[:12]})" if loc.installed_digest else ""
        note = f" [{loc.detail}]" if loc.detail else ""
        details.append((loc.scope, f"{loc.status}: {_shown(loc.path)}{suffix}{note}"))

    outdated = [loc for loc in installed if loc.status == "outdated"]
    modified = [loc for loc in installed if loc.status == "modified"]
    if not outdated and not modified:
        scopes = " and ".join(loc.scope for loc in installed)
        return Check(
            "skill",
            "Agent skill",
            "ok",
            f"installed agent skill ({scopes}) matches metab {report.version}",
            tuple(details),
        )

    if outdated:
        outdated_scopes = [loc.scope for loc in outdated]
        commands: list[str] = []
        if "claude_global" in outdated_scopes:
            commands.append("metab skill install --global --claude")
        elif "global" in outdated_scopes:
            commands.append("metab skill install --global")
        if "claude_project" in outdated_scopes:
            commands.append("metab skill install --project --claude")
        elif "project" in outdated_scopes:
            commands.append("metab skill install --project")
        primary_command = commands[0]
        if len(commands) == 1:
            remedy_text = "Update the installed agent skill to match this metab release:"
        else:
            extra = ", ".join(f"`{cmd}`" for cmd in commands[1:])
            remedy_text = (
                f"Update the installed agent skills to match this metab release (also run {extra}):"
            )
        scope_list = " and ".join(outdated_scopes)
        return Check(
            "skill",
            "Agent skill",
            "warning",
            f"installed agent skill ({scope_list}) differs from metab {report.version}",
            tuple(details),
            Remedy(remedy_text, command=primary_command),
        )

    modified_scopes = " and ".join(loc.scope for loc in modified)
    return Check(
        "skill",
        "Agent skill",
        "warning",
        f"installed agent skill ({modified_scopes}) has local modifications",
        tuple(details),
        Remedy(
            "Inspect local changes before overwriting or removing:",
            command="metab skill status",
        ),
    )


def doctor_checks(
    *,
    plugin_count: int,
    plugin_problems: Sequence[str],
    open_in: DoctorOpenIn,
    plugin_dirs: Sequence[Path] = (),
    disabled_plugin_count: int = 0,
    extra_checks: Sequence[Check] = (),
) -> tuple[Check, ...]:
    """Every check, in the order the report lists them."""

    running = running_app()
    if running is not None:
        app_path, app_minimum = running
        app_version = read_app_version(Path(app_path))
        metab_app_path: str | None = app_path
        looked_up = True
    else:
        app_path, app_minimum = open_in.app_path, open_in.app_minimum_metab
        app_version = open_in.app_version
        metab_app_path = app_path
        if metab_app_path is None:
            app_section = open_in.section.get("app")
            if (
                isinstance(app_section, dict)
                and app_section.get("code") == "app_too_old"
                and isinstance(app_section.get("bundle_path"), str)
            ):
                metab_app_path = app_section["bundle_path"]
        looked_up = open_in.section.get("app") is not None
    config = config_check(app_path=app_path, from_app=running is not None)
    skill = skill_check()
    return (
        plugins_check(plugin_count, plugin_problems, disabled_count=disabled_plugin_count),
        open_in_check(open_in, config_unreadable=config.state == "problem"),
        metab_check(
            app_path=metab_app_path,
            app_minimum=app_minimum,
            app_version=app_version,
            looked_up=looked_up,
            plugin_dirs=plugin_dirs,
        ),
        git_check(),
        config,
        cache_check(app_path=app_path),
        cache_filesystem_check(),
        fonts_check(),
        event_log_check(),
        skill,
        *extra_checks,
    )


__all__ = [
    "CHECKOUT_PROJECT",
    "CHECKOUT_VENV",
    "DOCTOR_APP_ENV",
    "LAUNCH_STORAGE_OVERRIDES",
    "METAB_UPGRADE_COMMANDS",
    "PIPX_METADATA",
    "STORAGE_OVERRIDES",
    "UV_RECEIPT",
    "Check",
    "CheckState",
    "MetabInstallMethod",
    "cache_check",
    "cache_filesystem_check",
    "config_check",
    "declares_this_project",
    "doctor_checks",
    "event_log_check",
    "fonts_check",
    "meets_release",
    "metab_check",
    "metab_install",
    "metab_upgrade_remedy",
    "open_in_check",
    "plugins_check",
    "running_app",
    "skill_check",
]
