"""Protocol-first trusted plugin backends (``mb-backend/v1``).

Provides the wire types, stdlib ``asyncio`` authenticated loopback HTTP/1.1
client, strict declarative remote manifest validation, deterministic overlay
ownership resolution, and language-neutral protocol conformance checks.
"""

from __future__ import annotations

from metabrowser.backends.protocol import (
    BACKEND_PROTOCOL_VERSION,
    BackendAssetEntry,
    BackendAssetMismatchError,
    BackendAuthError,
    BackendCapability,
    BackendEndpoint,
    BackendHealth,
    BackendManifestResponse,
    BackendOversizeError,
    BackendPeerChangedError,
    BackendPluginDeclaration,
    BackendProtocolError,
    BackendSaturatedError,
    BackendTimeoutError,
    BackendUnavailableError,
)

__all__ = [
    "BACKEND_PROTOCOL_VERSION",
    "BackendAssetEntry",
    "BackendAssetMismatchError",
    "BackendAuthError",
    "BackendCapability",
    "BackendEndpoint",
    "BackendHealth",
    "BackendManifestResponse",
    "BackendOversizeError",
    "BackendPeerChangedError",
    "BackendPluginDeclaration",
    "BackendProtocolError",
    "BackendSaturatedError",
    "BackendTimeoutError",
    "BackendUnavailableError",
]
