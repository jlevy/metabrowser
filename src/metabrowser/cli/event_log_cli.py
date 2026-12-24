"""Helpers for locating and listing Metabrowser's own event log without starting a server.

A served ``metab`` writes its event log to ``events/`` under the state directory
(:func:`metabrowser.event_log.log_directory`), and the event-log plugin opens a segment of
it as spans and latencies.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from metabrowser import event_log
from metabrowser.errors import CLIError


def configured_event_log_directory(environ: Mapping[str, str] | None = None) -> Path:
    """The configured event-log directory, whether or not it exists yet."""
    try:
        _state, directory = event_log.log_directory(environ)
    except ValueError as exc:
        raise CLIError(f"the event log's directory is not configured: {exc}") from exc
    return directory


def event_log_directory(environ: Mapping[str, str] | None = None) -> Path:
    """The directory the event log is in, or a :class:`CLIError` saying why there is none."""
    directory = configured_event_log_directory(environ)
    if not directory.is_dir():
        raise CLIError(
            f"there is no event log at {directory}: a served metab writes one there "
            f"({event_log.ENABLE_ENV}=0 turns it off, and a one-shot command writes none)"
        )
    return directory


def newest_segment(directory: Path) -> str:
    """The name of the segment most recently started in *directory*, or ``""`` for none."""
    files = event_log.list_files(directory)
    return files[0].name if files else ""


def event_log_listing(
    *, limit: int | None = None, environ: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """List event-log segments newest-first without importing or starting the server.

    Returns ``directory``, ``exists``, and ``files`` (each with ``name``, ``size_bytes``,
    ``modified``, ``pid``, ``started``, and ``segment``). When ``limit`` is provided,
    at most ``limit`` newest segments are included.
    """
    directory = configured_event_log_directory(environ)
    exists = directory.is_dir()
    files = event_log.list_files(directory) if exists else []
    if limit is not None:
        files = files[:limit]
    return {
        "directory": str(directory),
        "state": "present" if exists else "absent",
        "exists": exists,
        "files": [
            {
                "name": entry.name,
                "size_bytes": entry.bytes,
                "modified": entry.modified,
                "pid": entry.pid,
                "started": entry.started,
                "segment": entry.segment,
            }
            for entry in files
        ],
    }
