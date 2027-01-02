"""Wire protocol types, bounds, header policies, and errors for ``mb-backend/v1``.

All v1 plugin backends speak HTTP/1.1 over authenticated loopback
(``127.0.0.1:<port>`` or ``[::1]:<port>``) with mandatory bearer credentials on
every endpoint. Unix domain sockets remain a possible future transport without
changing the HTTP contract defined here.
"""

from __future__ import annotations

import ipaddress
import os
import re
import stat
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

BACKEND_PROTOCOL_VERSION: Final[str] = "mb-backend/v1"

# ── Measured/bounded defaults ──────────────────────────────────
# Provisional defaults calibrated as bounded ceilings for buffered v1 requests;
# paired measurements against a multi-kind backend will record empirical
# latencies beside each constant.

DEFAULT_HEALTH_TIMEOUT_S: Final[float] = 5.0
DEFAULT_MANIFEST_TIMEOUT_S: Final[float] = 10.0
DEFAULT_HOOK_TIMEOUT_S: Final[float] = 15.0
DEFAULT_STATIC_TIMEOUT_S: Final[float] = 10.0

# 2 MiB comfortably holds manifests + asset inventories for multi-plugin backends
# while preventing unbounded JSON buffering on handshake.
MAX_MANIFEST_BYTES: Final[int] = 2 * 1024 * 1024
# 16 MiB covers large graph/chart JSON responses and vendored layout bundles
# (such as elkjs) while bounding single-request RAM in the buffered v1 proxy.
MAX_HOOK_RESPONSE_BYTES: Final[int] = 16 * 1024 * 1024
MAX_STATIC_ASSET_BYTES: Final[int] = 16 * 1024 * 1024
MAX_REQUEST_BODY_BYTES: Final[int] = 4 * 1024 * 1024
MAX_HEALTH_BYTES: Final[int] = 64 * 1024
MAX_HEADER_BLOCK_BYTES: Final[int] = 64 * 1024

DEFAULT_MAX_CONCURRENT_REQUESTS: Final[int] = 16
DEFAULT_MAX_QUEUED_REQUESTS: Final[int] = 32
DEFAULT_CIRCUIT_BREAKER_FAILURES: Final[int] = 3
DEFAULT_CIRCUIT_BREAKER_COOLDOWN_S: Final[float] = 15.0

# ── Header policy ──────────────────────────────────────────────

# Strict outbound header allowlist forwarded from browser requests to a backend.
# Caller Authorization, Cookie, Host, hop-by-hop, and X-Metabrowser-* headers
# are never forwarded; host context headers are injected exactly once by core.
OUTBOUND_ALLOWED_HEADERS: Final[frozenset[str]] = frozenset(
    {
        "accept",
        "accept-encoding",
        "content-type",
        "if-none-match",
    }
)

# Hop-by-hop headers stripped from backend responses before forwarding.
HOP_BY_HOP_HEADERS: Final[frozenset[str]] = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        # RFC 9110 hop-by-hop transfer-coding negotiation header.
        "t" + "e",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)

# Response headers a backend is forbidden to emit. Any match causes the proxy
# to reject the response rather than passing authority-expanding headers to the
# single-origin browser page.
FORBIDDEN_RESPONSE_HEADER_EXACT: Final[frozenset[str]] = frozenset(
    {
        "set-cookie",
        "location",
    }
)
FORBIDDEN_RESPONSE_HEADER_PREFIXES: Final[tuple[str, ...]] = (
    "access-control-",
    "x-metabrowser-",
)

# Allowed backend response headers forwarded to the browser for hook replies.
INBOUND_ALLOWED_HOOK_HEADERS: Final[frozenset[str]] = frozenset(
    {
        "cache-control",
        "content-encoding",
        "content-type",
        "etag",
        "vary",
    }
)

_BACKEND_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_PLUGIN_NAME_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_INSTANCE_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._-]{8,128}$")
_SHA256_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}$")

BackendCapability = Literal["log_adapter", "table_source"]


# ── Error hierarchy ────────────────────────────────────────────


class BackendError(Exception):
    """Base error for all ``mb-backend/v1`` client and protocol failures."""


class BackendProtocolError(BackendError):
    """Malformed, invalid, or policy-violating backend HTTP response."""


class BackendAuthError(BackendError):
    """Missing, rejected, or unverified bearer authentication."""


class BackendPeerChangedError(BackendError):
    """Reconnected listener reported a different ``backend_id`` or ``instance_id``."""


class BackendTimeoutError(BackendError):
    """Request exceeded its deadline budget."""


class BackendOversizeError(BackendError):
    """Request or response body exceeded its measured byte limit."""


class BackendSaturatedError(BackendError):
    """Per-backend in-flight concurrency and queue budget is exhausted."""


class BackendUnavailableError(BackendError):
    """Backend refused connection, disconnected early, or circuit breaker is open."""


class BackendAssetMismatchError(BackendError):
    """Static asset missing from manifest inventory or failed length/SHA-256 verification."""


# ── Endpoint and token helpers ─────────────────────────────────


def validate_backend_id(backend_id: str) -> str:
    """Validate and return a canonical backend identifier."""
    if not _BACKEND_ID_PATTERN.fullmatch(backend_id):
        raise ValueError(
            f"invalid backend id {backend_id!r}: must match {_BACKEND_ID_PATTERN.pattern}"
        )
    return backend_id


def _is_loopback_host(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class BackendEndpoint:
    """Validated loopback HTTP endpoint for a ``mb-backend/v1`` backend."""

    backend_id: str
    host: str
    port: int

    @property
    def base_url(self) -> str:
        formatted = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{formatted}:{self.port}"

    @property
    def host_header(self) -> str:
        formatted = f"[{self.host}]" if ":" in self.host else self.host
        return f"{formatted}:{self.port}"

    @classmethod
    def from_url(cls, backend_id: str, url: str) -> BackendEndpoint:
        """Parse and validate a loopback ``http://`` backend URL.

        Refuses non-loopback hosts, non-HTTP schemes, embedded userinfo/secrets,
        query strings, fragments, and non-root paths so credentials never leak
        via URLs and SSRF to non-loopback targets is impossible by construction.
        """
        validated_id = validate_backend_id(backend_id)
        parts = urlsplit(url)
        if parts.scheme != "http":
            raise ValueError(
                f"backend '{validated_id}' URL must use http:// loopback transport, got {parts.scheme!r}"
            )
        if parts.username is not None or parts.password is not None:
            raise ValueError(
                f"backend '{validated_id}' URL must not embed credentials; pass --token-env or --token-file"
            )
        if parts.query or parts.fragment or parts.path not in ("", "/"):
            raise ValueError(
                f"backend '{validated_id}' URL must be an origin without path, query, or fragment"
            )
        host = parts.hostname
        if not host or not _is_loopback_host(host):
            raise ValueError(f"backend '{validated_id}' host {host!r} is not a loopback address")
        port = parts.port
        if port is None or not (1 <= port <= 65535):
            raise ValueError(f"backend '{validated_id}' URL must include an explicit port")
        return cls(backend_id=validated_id, host=host, port=port)


def default_token_env_name(backend_id: str) -> str:
    """Default environment variable name for a backend's bearer token."""
    normalized = re.sub(r"[^A-Za-z0-9]+", "_", backend_id).upper()
    return f"METABROWSER_BACKEND_TOKEN_{normalized}"


def read_token_from_env(
    env_var: str,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Read a non-empty bearer token from environment variable *env_var*."""
    source = os.environ if environ is None else environ
    token = source.get(env_var, "").strip()
    if not token:
        raise BackendAuthError(f"bearer token environment variable {env_var!r} is unset or empty")
    if any(ch in token for ch in ("\r", "\n")):
        raise BackendAuthError(f"bearer token in {env_var!r} contains line breaks")
    return token


def read_token_from_file(path: Path) -> str:
    """Read a non-empty bearer token from a private ``0600`` token file."""
    try:
        st = path.stat()
    except OSError as exc:
        raise BackendAuthError("token file could not be inspected") from exc
    if not stat.S_ISREG(st.st_mode):
        raise BackendAuthError("token file must be a regular file")
    if os.name == "posix" and (st.st_mode & 0o077) != 0:
        raise BackendAuthError("token file permissions are too open; require 0600")
    try:
        token = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise BackendAuthError("token file could not be read") from exc
    if not token or any(ch in token for ch in ("\r", "\n")):
        raise BackendAuthError("token file is empty or contains line breaks")
    return token


def redact_secrets(text: str, secrets: tuple[str, ...] = ()) -> str:
    """Scrub bearer tokens and Authorization header lines from log/diagnostic text."""
    redacted = re.sub(
        r"(?i)(authorization\s*:\s*bearer\s+)[^\s]+",
        r"\1<redacted>",
        text,
    )
    redacted = re.sub(
        r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{12,}",
        r"\1<redacted>",
        redacted,
    )
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, "<redacted>")
    return redacted


# ── Wire payload models ────────────────────────────────────────


def validate_relative_asset_path(value: str) -> str:
    """Ensure a manifest asset path is a safe, normalized relative POSIX path."""
    if not value or value.startswith("/") or "\\" in value:
        raise ValueError(f"invalid asset path {value!r}: must be a relative POSIX path")
    parts = value.split("/")
    for part in parts:
        if part in ("", ".", "..") or part.startswith("@"):
            raise ValueError(f"invalid asset path segment {part!r} in {value!r}")
    return value


class BackendHealth(BaseModel):
    """Response model for ``GET /_mb/health``."""

    model_config = ConfigDict(extra="forbid")

    protocol: str
    backend_id: str
    instance_id: str
    status: Literal["ok", "degraded"]
    plugins: list[str] = Field(default_factory=list)
    capabilities: list[BackendCapability] = Field(default_factory=list)
    detail: str | None = None

    @field_validator("protocol")
    @classmethod
    def _protocol_matches(cls, value: str) -> str:
        if value != BACKEND_PROTOCOL_VERSION:
            raise ValueError(
                f"unsupported backend protocol {value!r}; expected {BACKEND_PROTOCOL_VERSION!r}"
            )
        return value

    @field_validator("backend_id")
    @classmethod
    def _valid_backend_id(cls, value: str) -> str:
        return validate_backend_id(value)

    @field_validator("instance_id")
    @classmethod
    def _valid_instance_id(cls, value: str) -> str:
        if not _INSTANCE_ID_PATTERN.fullmatch(value):
            raise ValueError(f"invalid backend instance_id {value!r}")
        return value

    @field_validator("plugins")
    @classmethod
    def _valid_plugins(cls, values: list[str]) -> list[str]:
        for name in values:
            if not _PLUGIN_NAME_PATTERN.fullmatch(name):
                raise ValueError(f"invalid plugin name {name!r} in health payload")
        if len(set(values)) != len(values):
            raise ValueError("duplicate plugin names in health payload")
        return values


class BackendAssetEntry(BaseModel):
    """One declared static asset under ``GET /_mb/manifest``."""

    model_config = ConfigDict(extra="forbid")

    path: str
    sha256: str
    bytes: int = Field(ge=0, le=MAX_STATIC_ASSET_BYTES)

    @field_validator("path")
    @classmethod
    def _safe_path(cls, value: str) -> str:
        return validate_relative_asset_path(value)

    @field_validator("sha256")
    @classmethod
    def _valid_sha256(cls, value: str) -> str:
        lowered = value.lower()
        if not _SHA256_PATTERN.fullmatch(lowered):
            raise ValueError(f"invalid asset sha256 {value!r}")
        return lowered


class BackendPluginDeclaration(BaseModel):
    """One plugin entry returned by ``GET /_mb/manifest``."""

    model_config = ConfigDict(extra="forbid")

    name: str
    manifest_toml: str
    assets: list[BackendAssetEntry] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def _valid_name(cls, value: str) -> str:
        if not _PLUGIN_NAME_PATTERN.fullmatch(value):
            raise ValueError(f"invalid plugin name {value!r}")
        return value

    @field_validator("assets")
    @classmethod
    def _unique_assets(cls, assets: list[BackendAssetEntry]) -> list[BackendAssetEntry]:
        seen: set[str] = set()
        for entry in assets:
            if entry.path in seen:
                raise ValueError(f"duplicate asset path {entry.path!r} in manifest")
            seen.add(entry.path)
        return assets


class BackendManifestResponse(BaseModel):
    """Response model for ``GET /_mb/manifest``."""

    model_config = ConfigDict(extra="forbid")

    protocol: str
    generation: str = Field(min_length=1, max_length=128)
    plugins: list[BackendPluginDeclaration] = Field(default_factory=list)

    @field_validator("protocol")
    @classmethod
    def _protocol_matches(cls, value: str) -> str:
        if value != BACKEND_PROTOCOL_VERSION:
            raise ValueError(
                f"unsupported backend protocol {value!r}; expected {BACKEND_PROTOCOL_VERSION!r}"
            )
        return value

    @field_validator("plugins")
    @classmethod
    def _unique_plugins(
        cls, plugins: list[BackendPluginDeclaration]
    ) -> list[BackendPluginDeclaration]:
        seen: set[str] = set()
        for decl in plugins:
            if decl.name in seen:
                raise ValueError(f"duplicate plugin declaration {decl.name!r}")
            seen.add(decl.name)
        return plugins


def is_forbidden_response_header(name: str) -> bool:
    """Return whether backend response header *name* is prohibited by host policy."""
    lowered = name.lower()
    if lowered in FORBIDDEN_RESPONSE_HEADER_EXACT:
        return True
    return lowered.startswith(FORBIDDEN_RESPONSE_HEADER_PREFIXES)
