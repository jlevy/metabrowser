"""Core ``git`` :class:`~metabrowser.external_tools.ToolStatus` adapter for ``GET /api/tools``.

Separated from :mod:`metabrowser.external_tools` so the generic external-tool registry
stays tool-agnostic and never references ``git`` alongside its subprocess spawn helper.
All ``git`` subprocess execution still lives strictly inside :mod:`metabrowser.git.process`.
"""

from __future__ import annotations

from metabrowser.checkout_revisions import (
    PARTIAL_CLONE_GIT_MINIMUM,
    partial_clone_version_label,
)
from metabrowser.external_tools import ToolStatus
from metabrowser.git.file_ages import file_ages_availability
from metabrowser.git.process import (
    ACQUISITION_MINIMUM,
    acquisition_allowed,
    detect_git_version,
    git_executable,
    git_upgrade_remedy,
    required_acquisition_version_label,
)


def core_git_tool_status(*, fresh: bool = False) -> ToolStatus:
    """Build the core ``git`` :class:`ToolStatus` row for ``GET /api/tools``."""
    min_label = ".".join(str(part) for part in ACQUISITION_MINIMUM)
    if fresh:
        git_executable.cache_clear()
        detect_git_version.cache_clear()
    exe = git_executable()
    if exe is None:
        return ToolStatus(
            id="git",
            binary="git",
            display_name="Git",
            state="missing",
            enabled=False,
            path=None,
            version=None,
            min_version=min_label,
            meter_channel="git_sync",
            missing_state="warning",
            message="no git on PATH; cloning and Git history are unavailable.",
            remedy=git_upgrade_remedy(None),
            capabilities={
                "cloning": False,
                "partial_clone": False,
                "file_ages": False,
            },
            plugins=(),
            unaffected="browsing local folders and their filesystem times needs no Git",
        )

    version_tuple, line = detect_git_version()
    version_str = (
        ".".join(str(part) for part in version_tuple) if version_tuple is not None else None
    )
    cloning = acquisition_allowed(version_tuple)
    partial_clone = (
        cloning and version_tuple is not None and version_tuple >= PARTIAL_CLONE_GIT_MINIMUM
    )
    ages = file_ages_availability()
    capabilities: dict[str, object] = {
        "cloning": cloning,
        "partial_clone": partial_clone,
        "file_ages": bool(ages.available),
    }

    if version_tuple is None:
        return ToolStatus(
            id="git",
            binary="git",
            display_name="Git",
            state="failed",
            enabled=False,
            path=exe,
            version=None,
            min_version=min_label,
            meter_channel="git_sync",
            missing_state="warning",
            message="git did not name a version metab can read.",
            remedy=git_upgrade_remedy(exe),
            capabilities=capabilities,
            plugins=(),
            unaffected="browsing local folders and their filesystem times needs no Git",
        )

    if not cloning:
        return ToolStatus(
            id="git",
            binary="git",
            display_name="Git",
            state="too_old",
            enabled=False,
            path=exe,
            version=version_str,
            min_version=min_label,
            meter_channel="git_sync",
            missing_state="warning",
            message=(
                f"{line} is below the floor for cloning ({required_acquisition_version_label()})."
            ),
            remedy=git_upgrade_remedy(exe),
            capabilities=capabilities,
            plugins=(),
            unaffected="browsing local folders and their filesystem times needs no Git",
        )

    if not partial_clone:
        message = (
            f"{line} shows no branch or tag of a partial clone, which needs "
            f"{partial_clone_version_label()}."
        )
        remedy = git_upgrade_remedy(exe)
    elif not ages.available:
        message = ages.hint or "file ages on Git revisions are unavailable."
        remedy = git_upgrade_remedy(exe)
    else:
        message = f"{line}, which meets every floor."
        remedy = None

    return ToolStatus(
        id="git",
        binary="git",
        display_name="Git",
        state="ok",
        enabled=True,
        path=exe,
        version=version_str,
        min_version=min_label,
        meter_channel="git_sync",
        missing_state="warning",
        message=message,
        remedy=remedy,
        capabilities=capabilities,
        plugins=(),
        unaffected="browsing local folders and their filesystem times needs no Git",
    )


__all__ = ["core_git_tool_status"]
