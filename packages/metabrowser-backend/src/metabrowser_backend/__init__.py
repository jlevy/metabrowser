"""Optional zero-dependency helper for ``mb-backend/v1`` Python plugin backends."""

from __future__ import annotations

from metabrowser_backend.app import (
    BACKEND_PROTOCOL_VERSION,
    BackendApp,
    BackendRequest,
    BackendResponse,
    PathContainmentError,
    read_artifact_bytes,
    relativize_path,
    resolve_directory,
    resolve_path,
    run_backend_cli,
)

__all__ = [
    "BACKEND_PROTOCOL_VERSION",
    "BackendApp",
    "BackendRequest",
    "BackendResponse",
    "PathContainmentError",
    "read_artifact_bytes",
    "relativize_path",
    "resolve_directory",
    "resolve_path",
    "run_backend_cli",
]
