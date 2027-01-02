"""Guardian-supervised loopback sidecar lifecycle for approved ``mb-backend/v1`` backends.

- On macOS, reuses :class:`metabrowser.git.darwin_group.Guardian` so every
  supervised backend runs in a private Darwin session watched by an exclusive
  lifeline pipe; even a parent ``SIGKILL`` triggers deterministic session
  teardown across grandchildren.
- On Linux, spawns in a new session with ``PR_SET_PDEATHSIG(SIGTERM)`` and
  tears down the entire process group (``SIGTERM`` -> ``SIGKILL``).
- Authenticates every child with a fresh 256-bit bearer token passed via
  ``METABROWSER_BACKEND_TOKEN`` (never argv or URL), discovers the bound
  loopback port via an owner-only ``0600`` ``--ready-file``, captures redacted
  stderr into ``BackendManager``'s ring buffer, and re-verifies ``backends.toml``
  before every start and restart.
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import json
import logging
import os
import secrets
import signal
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from metabrowser.backends.control import run_directory
from metabrowser.backends.discovery import (
    CheckoutIdentity,
    DiscoveredBackend,
    discover_backends,
)
from metabrowser.backends.protocol import BackendEndpoint, redact_secrets
from metabrowser.backends.registry import (
    TrustRegistry,
    TrustRegistryError,
)
from metabrowser.plugin_loader.runtime import BackendManager

LOG = logging.getLogger(__name__)

STARTUP_READY_TIMEOUT_S: Final[float] = 15.0
STOP_GRACE_TIMEOUT_S: Final[float] = 3.0
READY_POLL_INTERVAL_S: Final[float] = 0.05

_CHILD_ENV_ALLOWLIST: Final[frozenset[str]] = frozenset(
    {
        "HOME",
        "USER",
        "LOGNAME",
        "PATH",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TMPDIR",
        "TZ",
        "SYSTEMROOT",
        "PATHEXT",
    }
)


def _linux_pdeathsig_preexec() -> None:  # pragma: no cover - Linux only
    try:
        libc = ctypes.CDLL("libc.so.6")
        pr_set_pdeathsig = 1
        libc.prctl(pr_set_pdeathsig, signal.SIGTERM)
    except Exception:
        pass


def build_sanitized_child_env(
    *,
    token: str,
    candidate: DiscoveredBackend,
    ready_file: Path,
    parent_env: dict[str, str] | None = None,
) -> dict[str, str]:
    """Construct a minimal child environment carrying only approved passthrough vars."""
    source = os.environ if parent_env is None else parent_env
    env: dict[str, str] = {}
    for key in _CHILD_ENV_ALLOWLIST:
        val = source.get(key)
        if val is not None:
            env[key] = val
    for key in candidate.env_passthrough:
        val = source.get(key)
        if val is not None:
            env[key] = val
    env["METABROWSER_BACKEND_TOKEN"] = token
    env["METABROWSER_BACKEND_ID"] = candidate.backend_id
    env["METABROWSER_SERVED_ROOT"] = str(candidate.served_root)
    env["METABROWSER_READY_FILE"] = str(ready_file)
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    return env


def build_supervised_argv(
    candidate: DiscoveredBackend,
    *,
    ready_file: Path,
) -> list[str]:
    """Build exact launch argv appending standard loopback handshake arguments."""
    argv = list(candidate.argv)
    argv.extend(
        [
            "--host",
            "127.0.0.1",
            "--port",
            "0",
            "--root",
            str(candidate.served_root),
            "--ready-file",
            str(ready_file),
            "--token-env",
            "METABROWSER_BACKEND_TOKEN",
            "--exit-on-eof",
        ]
    )
    return argv


@dataclass
class SupervisedProcess:
    """Live state of one guardian-supervised child backend process."""

    backend_id: str
    launch_digest: str
    token: str
    ready_file: Path
    endpoint: BackendEndpoint
    instance_id: str
    proc: asyncio.subprocess.Process
    guardian: Any | None = None
    stderr_task: asyncio.Task[None] | None = None

    async def stop(self) -> None:
        """Stop the child process group deterministically (including grandchildren)."""
        with contextlib.suppress(OSError):
            if self.proc.stdin is not None and not self.proc.stdin.is_closing():
                self.proc.stdin.close()
        if self.guardian is not None:
            with contextlib.suppress(Exception):
                await self.guardian.finish(preserve_cancellation=False, discard=self.proc)
        else:
            if self.proc.returncode is None:
                with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
                    if os.name == "posix":
                        os.killpg(self.proc.pid, signal.SIGTERM)
                    else:
                        self.proc.terminate()
                try:
                    await asyncio.wait_for(self.proc.wait(), timeout=STOP_GRACE_TIMEOUT_S)
                except TimeoutError:
                    with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
                        if os.name == "posix":
                            os.killpg(self.proc.pid, signal.SIGKILL)
                        else:
                            self.proc.kill()
                    with contextlib.suppress(Exception):
                        await asyncio.wait_for(self.proc.wait(), timeout=2.0)
        if self.stderr_task is not None and not self.stderr_task.done():
            self.stderr_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self.stderr_task
        with contextlib.suppress(OSError):
            self.ready_file.unlink()


async def _wait_for_ready_file(
    ready_file: Path,
    proc: asyncio.subprocess.Process,
    *,
    timeout_s: float,
) -> tuple[int, str]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc.returncode is not None:
            raise RuntimeError(f"backend process exited early with status {proc.returncode}")
        if ready_file.is_file():
            try:
                raw = ready_file.read_text(encoding="utf-8").strip()
                if raw:
                    payload = json.loads(raw)
                    port = int(payload["port"])
                    instance_id = str(payload["instance_id"])
                    if 1 <= port <= 65535 and instance_id:
                        return port, instance_id
            except (
                OSError,
                UnicodeDecodeError,
                json.JSONDecodeError,
                KeyError,
                TypeError,
                ValueError,
            ):
                pass
        await asyncio.sleep(READY_POLL_INTERVAL_S)
    raise TimeoutError(f"backend did not write ready file within {timeout_s:.1f}s")


async def spawn_supervised_backend(
    candidate: DiscoveredBackend,
    *,
    state_dir: Path | None = None,
    on_stderr_line: Callable[[str], None] | None = None,
    startup_timeout_s: float = STARTUP_READY_TIMEOUT_S,
) -> SupervisedProcess:
    """Spawn one approved backend under a session guardian and wait for its ``--ready-file``."""
    token = secrets.token_hex(32)
    run_dir = run_directory(state_dir)
    ready_file = run_dir / f"ready-{candidate.backend_id}-{os.getpid()}-{secrets.token_hex(6)}.json"
    with contextlib.suppress(OSError):
        ready_file.unlink()

    env = build_sanitized_child_env(
        token=token,
        candidate=candidate,
        ready_file=ready_file,
    )
    argv = build_supervised_argv(candidate, ready_file=ready_file)

    guardian: Any | None = None
    if sys.platform == "darwin":
        from metabrowser.git.darwin_group import Guardian

        guardian = Guardian()
        proc = await guardian.start(
            argv,
            cwd=str(candidate.exec_cwd),
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
    else:
        kwargs: dict[str, Any] = {
            "cwd": str(candidate.exec_cwd),
            "env": env,
            "stdin": asyncio.subprocess.PIPE,
            "stdout": asyncio.subprocess.DEVNULL,
            "stderr": asyncio.subprocess.PIPE,
            "start_new_session": True,
        }
        if sys.platform.startswith("linux"):
            kwargs["preexec_fn"] = _linux_pdeathsig_preexec
        proc = await asyncio.create_subprocess_exec(*argv, **kwargs)

    startup_stderr: list[str] = []

    async def _pump_stderr() -> None:
        if proc.stderr is None:
            return
        while True:
            raw = await proc.stderr.readline()
            if not raw:
                break
            line = redact_secrets(raw.decode("utf-8", errors="replace").rstrip("\r\n"), (token,))
            if len(startup_stderr) < 20:
                startup_stderr.append(line)
            if on_stderr_line is not None:
                on_stderr_line(line)

    stderr_task = asyncio.create_task(
        _pump_stderr(), name=f"mb-backend-stderr-{candidate.backend_id}"
    )

    try:
        port, instance_id = await _wait_for_ready_file(
            ready_file, proc, timeout_s=startup_timeout_s
        )
    except BaseException as exc:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(stderr_task, timeout=0.3)
        temp = SupervisedProcess(
            backend_id=candidate.backend_id,
            launch_digest=candidate.launch_digest,
            token=token,
            ready_file=ready_file,
            endpoint=BackendEndpoint(backend_id=candidate.backend_id, host="127.0.0.1", port=1),
            instance_id="",
            proc=proc,
            guardian=guardian,
            stderr_task=stderr_task,
        )
        await temp.stop()
        if isinstance(exc, RuntimeError) and startup_stderr:
            tail = " | ".join(startup_stderr[-5:])
            raise RuntimeError(f"{exc}: {tail}") from exc
        raise
    finally:
        with contextlib.suppress(OSError):
            ready_file.unlink()

    return SupervisedProcess(
        backend_id=candidate.backend_id,
        launch_digest=candidate.launch_digest,
        token=token,
        ready_file=ready_file,
        endpoint=BackendEndpoint(backend_id=candidate.backend_id, host="127.0.0.1", port=port),
        instance_id=instance_id,
        proc=proc,
        guardian=guardian,
        stderr_task=stderr_task,
    )


class BackendSupervisor:
    """Coordinates discovery, trust verification, and guardian-supervised backend processes."""

    def __init__(
        self,
        manager: BackendManager,
        *,
        registry: TrustRegistry | None = None,
        root_provider: Callable[[], Path | None] | None = None,
        state_dir: Path | None = None,
    ) -> None:
        self._manager = manager
        self._registry = registry or TrustRegistry(state_dir=state_dir)
        self._root_provider = root_provider
        self._state_dir = state_dir
        self._lock = asyncio.Lock()
        self._processes: dict[str, SupervisedProcess] = {}

    @property
    def registry(self) -> TrustRegistry:
        return self._registry

    def _current_root(self) -> Path | None:
        if self._root_provider is not None:
            return self._root_provider()
        return None

    def discover_with_trust(
        self,
        root: Path | None = None,
    ) -> tuple[CheckoutIdentity, list[dict[str, Any]]]:
        """Discover candidates for *root* and annotate each with its trust evaluation."""
        target = root or self._current_root()
        if target is None:
            raise RuntimeError("no served root available for backend discovery")
        checkout, discovered = discover_backends(target)
        # Merge any manually registered commands scoped to this checkout.
        by_id: dict[str, DiscoveredBackend] = {c.backend_id: c for c in discovered}
        for manual in self._registry.manual_candidates_for(checkout):
            if manual.backend_id not in by_id:
                by_id[manual.backend_id] = manual
        rows: list[dict[str, Any]] = []
        for bid in sorted(by_id):
            cand = by_id[bid]
            trust_status, record = self._registry.evaluate_trust(checkout, cand)
            rows.append(
                {
                    **cand.to_wire_dict(),
                    "trust_status": trust_status,
                    "approved_digest": record.launch_digest if record is not None else None,
                    "decision": record.decision if record is not None else None,
                    "supervised": bid in self._processes,
                }
            )
        return checkout, rows

    def _find_candidate(
        self, root: Path, backend_id: str
    ) -> tuple[CheckoutIdentity, DiscoveredBackend | None]:
        checkout, discovered = discover_backends(root)
        for cand in discovered:
            if cand.backend_id == backend_id:
                return checkout, cand
        for manual in self._registry.manual_candidates_for(checkout):
            if manual.backend_id == backend_id:
                return checkout, manual
        return checkout, None

    async def start_approved_for_root(self, root: Path) -> list[str]:
        """Start every already-approved backend for *root* (non-blocking fail-closed)."""
        started: list[str] = []
        try:
            checkout, rows = self.discover_with_trust(root)
        except TrustRegistryError as exc:
            LOG.error("trust registry failed closed; not starting supervised backends: %s", exc)
            return started
        del checkout
        for row in rows:
            if row["trust_status"] == "approved":
                bid = str(row["id"])
                try:
                    await self.enable_approved(bid, root=root)
                    started.append(bid)
                except Exception as exc:
                    LOG.warning("approved backend '%s' failed to start: %s", bid, exc)
        return started

    async def enable_approved(
        self,
        backend_id: str,
        *,
        expected_digest: str | None = None,
        root: Path | None = None,
    ) -> dict[str, Any]:
        """Start and attach an already-approved backend after re-verifying ``backends.toml``."""
        target = root or self._current_root()
        if target is None:
            raise PermissionError("no trusted worktree root is active")
        checkout, candidate = self._find_candidate(target, backend_id)
        if candidate is None:
            raise LookupError(f"backend '{backend_id}' was not discovered for {target}")
        trust_status, record = self._registry.evaluate_trust(checkout, candidate)
        if trust_status != "approved" or record is None:
            raise PermissionError(
                f"backend '{backend_id}' is not approved ({trust_status}); "
                f"run `metab backends enable {backend_id}` to review and approve"
            )
        if expected_digest is not None and expected_digest != candidate.launch_digest:
            raise PermissionError(
                f"launch_digest mismatch for backend '{backend_id}' (digest_changed)"
            )

        async with self._lock:
            existing = self._processes.pop(backend_id, None)
            if existing is not None:
                await existing.stop()

            def _log_stderr(line: str) -> None:
                entry = self._manager._backends.get(backend_id)
                if entry is not None:
                    entry.append_log(f"[stderr] {line}")

            proc = await spawn_supervised_backend(
                candidate,
                state_dir=self._state_dir,
                on_stderr_line=_log_stderr,
            )
            self._processes[backend_id] = proc

        try:
            wire = await self._manager.attach_external(
                backend_id,
                proc.endpoint,
                token=proc.token,
                served_root=target,
            )
            entry = self._manager._backends.get(backend_id)
            if entry is not None:
                entry.source_kind = "supervised"
                wire = entry.to_wire_dict()
            return wire
        except BaseException:
            await self.stop_backend(backend_id)
            raise

    async def restart_approved(
        self,
        backend_id: str,
        *,
        expected_digest: str | None = None,
        root: Path | None = None,
    ) -> dict[str, Any]:
        """Re-check ``backends.toml`` and restart *backend_id* if still approved."""
        await self.stop_backend(backend_id)
        return await self.enable_approved(
            backend_id,
            expected_digest=expected_digest,
            root=root,
        )

    async def stop_backend(self, backend_id: str) -> bool:
        """Stop supervised child (if running) and detach from ``BackendManager``."""
        async with self._lock:
            proc = self._processes.pop(backend_id, None)
        if proc is not None:
            await proc.stop()
        detached = await self._manager.detach(backend_id)
        return proc is not None or detached

    async def aclose(self) -> None:
        async with self._lock:
            procs = list(self._processes.values())
            self._processes.clear()
        for proc in procs:
            with contextlib.suppress(Exception):
                await proc.stop()


__all__ = [
    "STARTUP_READY_TIMEOUT_S",
    "STOP_GRACE_TIMEOUT_S",
    "BackendSupervisor",
    "SupervisedProcess",
    "build_sanitized_child_env",
    "build_supervised_argv",
    "spawn_supervised_backend",
]
