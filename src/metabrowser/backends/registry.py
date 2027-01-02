"""Fail-closed, ``DirLock``-protected user trust registry for supervised plugin backends.

Stored at ``state_directory() / "backends.toml"`` with owner-only ``0600``
permissions. Unlike best-effort caches, a damaged or unreadable trust registry
**fails closed** (:class:`TrustRegistryCorruptError`) and never auto-resets or
silently grants execution authority.

All read-modify-write mutations execute inside an NFS-safe
:class:`~metabrowser.dir_lock.DirLock` (``.backends.lock``) followed by an
atomic rename so concurrent CLI/app operations never lose each other's updates.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import secrets
import stat
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Literal

from metabrowser.backends.control import list_running_servers, send_control_request
from metabrowser.backends.discovery import (
    CheckoutIdentity,
    DiscoveredBackend,
    compute_launch_digest,
)
from metabrowser.backends.protocol import validate_backend_id
from metabrowser.dir_lock import DirLock
from metabrowser.home import (
    PrivateFileTooLargeError,
    PrivateStorageError,
    StorageDirectoryError,
    ensure_storage_root,
    read_private_file_bounded,
    state_directory,
    write_private_file_atomic,
)

LOG = logging.getLogger(__name__)

TRUST_SCHEMA_VERSION: Final[int] = 1
TRUST_FILE_NAME: Final[str] = "backends.toml"
TRUST_LOCK_DIR: Final[str] = ".backends.lock"
TRUST_LOCK_WAIT_S: Final[float] = 10.0
MAX_TRUST_FILE_BYTES: Final[int] = 1024 * 1024
CLONE_TOKEN_FILENAME: Final[str] = "metabrowser-clone-id"

TrustDecision = Literal["approved", "disabled", "revoked"]
TrustEvaluationStatus = Literal[
    "approved",
    "unapproved",
    "digest_changed",
    "disabled",
    "revoked",
    "environment_missing",
    "invalid",
]


class TrustRegistryError(Exception):
    """Base error for trust registry failures."""


class TrustRegistryCorruptError(TrustRegistryError):
    """Raised when ``backends.toml`` is damaged, oversized, or has unsafe permissions."""


class TrustRegistryFutureFormatError(TrustRegistryError):
    """Raised when ``backends.toml`` was written by a newer schema version."""


def _utc_now_iso() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _toml_quote(value: str) -> str:
    return json.dumps(value)


def _format_toml_array(values: Sequence[str]) -> str:
    return "[" + ", ".join(_toml_quote(v) for v in values) + "]"


@dataclass(frozen=True, slots=True)
class TrustRecord:
    """One persisted approval, disable, or revocation decision in ``backends.toml``."""

    scope_key: str
    backend_id: str
    decision: TrustDecision
    launch_digest: str
    exec_cwd: str
    source: str
    argv: tuple[str, ...]
    env_passthrough: tuple[str, ...]
    entry_point: str | None
    updated_at: str
    approved_at: str | None = None

    def to_wire_dict(self) -> dict[str, Any]:
        return {
            "scope_key": self.scope_key,
            "backend_id": self.backend_id,
            "decision": self.decision,
            "launch_digest": self.launch_digest,
            "exec_cwd": self.exec_cwd,
            "source": self.source,
            "argv": list(self.argv),
            "env_passthrough": list(self.env_passthrough),
            "entry_point": self.entry_point,
            "approved_at": self.approved_at,
            "updated_at": self.updated_at,
        }


def read_clone_token(checkout: CheckoutIdentity) -> str | None:
    """Passively read the local clone token under ``<git_common_dir>/metabrowser-clone-id``."""
    if checkout.git_common_dir is None:
        return None
    token_path = checkout.git_common_dir / CLONE_TOKEN_FILENAME
    if not token_path.is_file():
        return None
    try:
        raw = token_path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return raw if raw and len(raw) <= 128 else None


def ensure_clone_token(checkout: CheckoutIdentity) -> str | None:
    """Read or create the local clone token when recording a trust decision."""
    if checkout.git_common_dir is None:
        return None
    existing = read_clone_token(checkout)
    if existing is not None:
        return existing
    token = secrets.token_hex(16)
    token_path = checkout.git_common_dir / CLONE_TOKEN_FILENAME
    tmp = token_path.with_name(f".{CLONE_TOKEN_FILENAME}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, (token + "\n").encode("utf-8"))
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise
    os.close(fd)
    os.replace(tmp, token_path)
    return token


def scope_key_for_checkout(
    checkout: CheckoutIdentity,
    *,
    create_clone_token: bool = False,
) -> str:
    """Compute the scope key binding approvals to this clone and execution root.

    - For Git checkouts: ``git:<clone_token>:<exec_cwd>`` so re-cloning a repo
      at the same path generates a fresh clone token and never inherits prior
      approval, while an unmodified linked worktree sharing ``primary_checkout``
      as ``exec_cwd`` shares the primary checkout's scope key!
    - For a linked worktree with local overrides: ``exec_cwd`` is ``served_root``,
      yielding a distinct scope key requiring separate explicit approval.
    - For plain folders: ``dir:<exec_cwd>``.
    """
    exec_cwd = checkout.default_exec_cwd.resolve()
    if checkout.git_common_dir is not None:
        token = ensure_clone_token(checkout) if create_clone_token else read_clone_token(checkout)
        if token is not None:
            return f"git:{token}:{exec_cwd}"
        return f"git:uninitialized:{exec_cwd}"
    return f"dir:{exec_cwd}"


def _serialize_registry(records: Sequence[TrustRecord]) -> bytes:
    lines: list[str] = [
        "# Metabrowser plugin backend trust registry (owner-only; managed by `metab backends`).",
        f"schema_version = {TRUST_SCHEMA_VERSION}",
        "",
    ]
    for rec in sorted(records, key=lambda r: (r.scope_key, r.backend_id)):
        lines.append("[[entry]]")
        lines.append(f"scope_key = {_toml_quote(rec.scope_key)}")
        lines.append(f"backend_id = {_toml_quote(rec.backend_id)}")
        lines.append(f"decision = {_toml_quote(rec.decision)}")
        lines.append(f"launch_digest = {_toml_quote(rec.launch_digest)}")
        lines.append(f"exec_cwd = {_toml_quote(rec.exec_cwd)}")
        lines.append(f"source = {_toml_quote(rec.source)}")
        lines.append(f"argv = {_format_toml_array(rec.argv)}")
        lines.append(f"env_passthrough = {_format_toml_array(rec.env_passthrough)}")
        if rec.entry_point is not None:
            lines.append(f"entry_point = {_toml_quote(rec.entry_point)}")
        if rec.approved_at is not None:
            lines.append(f"approved_at = {_toml_quote(rec.approved_at)}")
        lines.append(f"updated_at = {_toml_quote(rec.updated_at)}")
        lines.append("")
    return ("\n".join(lines)).encode("utf-8")


def _parse_registry(raw: bytes, path: Path) -> list[TrustRecord]:
    try:
        data = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise TrustRegistryCorruptError(
            f"trust registry {path} is malformed TOML and cannot be trusted"
        ) from exc
    version = data.get("schema_version")
    if not isinstance(version, int):
        raise TrustRegistryCorruptError(f"trust registry {path} is missing integer schema_version")
    if version > TRUST_SCHEMA_VERSION:
        raise TrustRegistryFutureFormatError(
            f"trust registry {path} uses schema_version {version}, newer than supported "
            f"version {TRUST_SCHEMA_VERSION}"
        )
    if version != TRUST_SCHEMA_VERSION:
        raise TrustRegistryCorruptError(
            f"trust registry {path} has unsupported schema_version {version}"
        )
    raw_entries = data.get("entry", [])
    if not isinstance(raw_entries, list):
        raise TrustRegistryCorruptError(f"trust registry {path} 'entry' must be an array of tables")

    records: list[TrustRecord] = []
    seen_keys: set[tuple[str, str]] = set()
    for idx, item in enumerate(raw_entries):
        if not isinstance(item, dict):
            raise TrustRegistryCorruptError(f"trust registry {path} entry[{idx}] is not a table")
        try:
            scope_key = str(item["scope_key"])
            backend_id = validate_backend_id(str(item["backend_id"]))
            decision_raw = str(item["decision"])
            if decision_raw not in ("approved", "disabled", "revoked"):
                raise ValueError(f"invalid decision {decision_raw!r}")
            decision: TrustDecision = decision_raw  # type: ignore[assignment]
            launch_digest = str(item["launch_digest"])
            exec_cwd = str(item["exec_cwd"])
            source = str(item["source"])
            argv_raw = item.get("argv", [])
            env_raw = item.get("env_passthrough", [])
            if not isinstance(argv_raw, list) or not all(isinstance(x, str) for x in argv_raw):
                raise ValueError("argv must be a list of strings")
            if not isinstance(env_raw, list) or not all(isinstance(x, str) for x in env_raw):
                raise ValueError("env_passthrough must be a list of strings")
            entry_point_raw = item.get("entry_point")
            entry_point = str(entry_point_raw) if entry_point_raw is not None else None
            approved_at_raw = item.get("approved_at")
            approved_at = str(approved_at_raw) if approved_at_raw is not None else None
            updated_at = str(item["updated_at"])
        except (KeyError, TypeError, ValueError) as exc:
            raise TrustRegistryCorruptError(
                f"trust registry {path} entry[{idx}] is invalid"
            ) from exc
        key = (scope_key, backend_id)
        if key in seen_keys:
            raise TrustRegistryCorruptError(
                f"trust registry {path} contains duplicate entry for {key!r}"
            )
        seen_keys.add(key)
        records.append(
            TrustRecord(
                scope_key=scope_key,
                backend_id=backend_id,
                decision=decision,
                launch_digest=launch_digest,
                exec_cwd=exec_cwd,
                source=source,
                argv=tuple(argv_raw),
                env_passthrough=tuple(env_raw),
                entry_point=entry_point,
                approved_at=approved_at,
                updated_at=updated_at,
            )
        )
    return records


class TrustRegistry:
    """Owner-only, fail-closed, ``DirLock``-serialized backend trust registry."""

    def __init__(self, state_dir: Path | None = None) -> None:
        self._state_dir_override = state_dir

    @property
    def state_dir(self) -> Path:
        return (
            self._state_dir_override.expanduser().resolve()
            if self._state_dir_override is not None
            else state_directory()
        )

    @property
    def path(self) -> Path:
        return self.state_dir / TRUST_FILE_NAME

    def _lock(self) -> DirLock:
        return DirLock(self.state_dir, TRUST_LOCK_DIR, timeout_s=TRUST_LOCK_WAIT_S)

    def read_records(self) -> list[TrustRecord]:
        """Read and strictly validate ``backends.toml``; fails closed on any damage."""
        target = self.path
        if not target.exists():
            return []
        try:
            st = target.lstat()
        except OSError as exc:
            raise TrustRegistryCorruptError(f"cannot inspect trust registry {target}") from exc
        if not stat.S_ISREG(st.st_mode):
            raise TrustRegistryCorruptError(f"trust registry {target} must be a regular file")
        if os.name == "posix" and (st.st_mode & 0o077):
            raise TrustRegistryCorruptError(
                f"trust registry {target} has unsafe permissions {oct(stat.S_IMODE(st.st_mode))}; "
                "expected 0600"
            )
        try:
            raw = read_private_file_bounded(
                self.state_dir,
                TRUST_FILE_NAME,
                max_bytes=MAX_TRUST_FILE_BYTES,
                shared="refuse",
            )
        except FileNotFoundError:
            return []
        except (PrivateFileTooLargeError, PrivateStorageError, OSError) as exc:
            raise TrustRegistryCorruptError(f"cannot read trust registry {target}") from exc
        return _parse_registry(raw, target)

    def _write_records_locked(self, records: Sequence[TrustRecord]) -> None:
        try:
            ensure_storage_root(self.state_dir)
        except (StorageDirectoryError, OSError) as exc:
            raise TrustRegistryCorruptError("cannot prepare state directory") from exc
        encoded = _serialize_registry(records)
        write_private_file_atomic(
            self.state_dir,
            TRUST_FILE_NAME,
            encoded,
            lock_temporaries=False,
        )

    def lookup(self, scope_key: str, backend_id: str) -> TrustRecord | None:
        for rec in self.read_records():
            if rec.scope_key == scope_key and rec.backend_id == backend_id:
                return rec
        return None

    def manual_candidates_for(self, checkout: CheckoutIdentity) -> list[DiscoveredBackend]:
        """Return manually added (`metab backends add`) backends scoped to *checkout*."""
        scope_key = scope_key_for_checkout(checkout, create_clone_token=False)
        out: list[DiscoveredBackend] = []
        for rec in self.read_records():
            if rec.scope_key == scope_key and rec.source == "manual":
                out.append(
                    DiscoveredBackend(
                        backend_id=rec.backend_id,
                        name=rec.backend_id,
                        description="manually configured backend",
                        source="manual",
                        exec_cwd=Path(rec.exec_cwd),
                        served_root=checkout.served_root,
                        argv=rec.argv,
                        env_passthrough=rec.env_passthrough,
                        entry_point=rec.entry_point,
                        launch_digest=rec.launch_digest,
                        status="ready",
                        error=None,
                        inherited_from_primary=(
                            checkout.is_linked_worktree and not checkout.worktree_has_local_provider
                        ),
                    )
                )
        return out

    def evaluate_trust(
        self,
        checkout: CheckoutIdentity,
        candidate: DiscoveredBackend,
    ) -> tuple[TrustEvaluationStatus, TrustRecord | None]:
        """Evaluate *candidate* against ``backends.toml`` with fail-closed digest verification."""
        if candidate.status == "environment_missing":
            return "environment_missing", None
        if candidate.status == "invalid":
            return "invalid", None
        scope_key = scope_key_for_checkout(checkout, create_clone_token=False)
        rec = self.lookup(scope_key, candidate.backend_id)
        if rec is None:
            return "unapproved", None
        if rec.decision == "revoked":
            return "revoked", rec
        if rec.decision == "disabled":
            return "disabled", rec
        if rec.launch_digest != candidate.launch_digest or rec.exec_cwd != str(
            candidate.exec_cwd.resolve()
        ):
            return "digest_changed", rec
        return "approved", rec

    def _mutate(
        self,
        updater: Any,
    ) -> Any:
        ensure_storage_root(self.state_dir)
        with self._lock():
            records = self.read_records()
            new_records, result = updater(records)
            self._write_records_locked(new_records)
            return result

    def approve(
        self,
        checkout: CheckoutIdentity,
        candidate: DiscoveredBackend,
    ) -> TrustRecord:
        """Record explicit approval bound to *candidate*'s exact ``launch_digest``."""
        if candidate.status != "ready":
            raise TrustRegistryError(
                f"cannot approve backend '{candidate.backend_id}' with status '{candidate.status}'"
            )
        scope_key = scope_key_for_checkout(checkout, create_clone_token=True)
        now = _utc_now_iso()
        new_rec = TrustRecord(
            scope_key=scope_key,
            backend_id=candidate.backend_id,
            decision="approved",
            launch_digest=candidate.launch_digest,
            exec_cwd=str(candidate.exec_cwd.resolve()),
            source=candidate.source,
            argv=candidate.argv,
            env_passthrough=candidate.env_passthrough,
            entry_point=candidate.entry_point,
            approved_at=now,
            updated_at=now,
        )

        def _update(records: list[TrustRecord]) -> tuple[list[TrustRecord], TrustRecord]:
            kept = [
                r
                for r in records
                if not (r.scope_key == scope_key and r.backend_id == candidate.backend_id)
            ]
            kept.append(new_rec)
            return kept, new_rec

        return self._mutate(_update)

    def add_manual(
        self,
        checkout: CheckoutIdentity,
        backend_id: str,
        *,
        argv: Sequence[str],
        env_passthrough: Sequence[str] = (),
        exec_cwd: Path | None = None,
    ) -> TrustRecord:
        """Add and approve an explicit operator-configured command in ``backends.toml``."""
        validated_id = validate_backend_id(backend_id)
        if not argv:
            raise TrustRegistryError("command argv cannot be empty")
        cwd = (exec_cwd or checkout.default_exec_cwd).resolve()
        digest = compute_launch_digest(
            backend_id=validated_id,
            source="manual",
            exec_cwd=cwd,
            argv=argv,
            env_passthrough=env_passthrough,
            entry_point=None,
        )
        candidate = DiscoveredBackend(
            backend_id=validated_id,
            name=validated_id,
            description="manually configured backend",
            source="manual",
            exec_cwd=cwd,
            served_root=checkout.served_root,
            argv=tuple(argv),
            env_passthrough=tuple(sorted(set(env_passthrough))),
            entry_point=None,
            launch_digest=digest,
            status="ready",
        )
        return self.approve(checkout, candidate)

    def set_decision(
        self,
        checkout: CheckoutIdentity,
        backend_id: str,
        decision: Literal["disabled", "revoked"],
    ) -> TrustRecord:
        """Transition *backend_id* to ``disabled`` or ``revoked`` under ``DirLock``."""
        validated_id = validate_backend_id(backend_id)
        scope_key = scope_key_for_checkout(checkout, create_clone_token=True)
        now = _utc_now_iso()

        def _update(records: list[TrustRecord]) -> tuple[list[TrustRecord], TrustRecord]:
            existing = next(
                (r for r in records if r.scope_key == scope_key and r.backend_id == validated_id),
                None,
            )
            kept = [
                r
                for r in records
                if not (r.scope_key == scope_key and r.backend_id == validated_id)
            ]
            updated = TrustRecord(
                scope_key=scope_key,
                backend_id=validated_id,
                decision=decision,
                launch_digest=existing.launch_digest if existing is not None else "",
                exec_cwd=existing.exec_cwd
                if existing is not None
                else str(checkout.default_exec_cwd.resolve()),
                source=existing.source if existing is not None else "manifest",
                argv=existing.argv if existing is not None else (),
                env_passthrough=existing.env_passthrough if existing is not None else (),
                entry_point=existing.entry_point if existing is not None else None,
                approved_at=existing.approved_at if existing is not None else None,
                updated_at=now,
            )
            kept.append(updated)
            return kept, updated

        return self._mutate(_update)

    def remove(self, checkout: CheckoutIdentity, backend_id: str) -> bool:
        """Delete a trust record for *(checkout, backend_id)* under ``DirLock``."""
        validated_id = validate_backend_id(backend_id)
        scope_key = scope_key_for_checkout(checkout, create_clone_token=False)

        def _update(records: list[TrustRecord]) -> tuple[list[TrustRecord], bool]:
            kept = [
                r
                for r in records
                if not (r.scope_key == scope_key and r.backend_id == validated_id)
            ]
            removed = len(kept) != len(records)
            return kept, removed

        return bool(self._mutate(_update))


async def broadcast_control_action(
    checkout: CheckoutIdentity,
    *,
    path: str,
    payload: dict[str, Any],
    state_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Notify every live ``metab serve`` serving *checkout* (or a linked worktree of it)."""
    from metabrowser.backends.discovery import resolve_checkout_identity

    servers = list_running_servers(state_dir=state_dir)
    results: list[dict[str, Any]] = []
    for desc in servers:
        srv_checkout = resolve_checkout_identity(desc.root)
        matches = (
            srv_checkout.served_root == checkout.served_root
            or srv_checkout.primary_checkout == checkout.primary_checkout
            or (
                checkout.git_common_dir is not None
                and srv_checkout.git_common_dir == checkout.git_common_dir
            )
        )
        if not matches:
            continue
        try:
            status, reply = await send_control_request(desc, "POST", path, payload)
            results.append({"instance_id": desc.instance_id, "status": status, "reply": reply})
        except Exception as exc:
            results.append(
                {
                    "instance_id": desc.instance_id,
                    "status": 0,
                    "error": "Could not reach running server control listener.",
                    "detail": str(exc),
                }
            )
    return results


def broadcast_revoke_sync(
    checkout: CheckoutIdentity,
    backend_id: str,
    *,
    state_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Synchronously broadcast live revocation to all matching running servers."""
    return asyncio.run(
        broadcast_control_action(
            checkout,
            path="/_control/revoke",
            payload={"backend_id": backend_id},
            state_dir=state_dir,
        )
    )


__all__ = [
    "CLONE_TOKEN_FILENAME",
    "MAX_TRUST_FILE_BYTES",
    "TRUST_FILE_NAME",
    "TRUST_LOCK_DIR",
    "TRUST_SCHEMA_VERSION",
    "TrustDecision",
    "TrustEvaluationStatus",
    "TrustRecord",
    "TrustRegistry",
    "TrustRegistryCorruptError",
    "TrustRegistryError",
    "TrustRegistryFutureFormatError",
    "broadcast_control_action",
    "broadcast_revoke_sync",
    "ensure_clone_token",
    "read_clone_token",
    "scope_key_for_checkout",
]
