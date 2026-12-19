"""Ownership of a private Darwin session during launch, execution and teardown.

The parent owns one exclusive lifeline writer before the bootstrap can fork. Cleanup
closes it and waits for both the actual leader reap and the guardian's ESRCH byte.
"""

from __future__ import annotations

import asyncio
import errno
import logging
import os
import re
import select
import sys
import weakref
from collections.abc import Callable, Sequence
from contextlib import ExitStack, closing
from typing import Any, Final

from metabrowser.git import _darwin_group_bootstrap as bootstrap

log = logging.getLogger(__name__)
# Allow the helper to emit its own bounded timeout packet before the wrapper expires.
STARTUP_TIMEOUT_S: Final[float] = bootstrap.READY_TIMEOUT_S + 1.0
COMPLETION_TIMEOUT_S: Final[float] = bootstrap.CLEANUP_TIMEOUT_S + 1.0
_STATUS_MAX_BYTES: Final[int] = 32
_ERROR_PACKET = re.compile(rb"R?E([0-9]{1,10})\n")
_OWNERS: weakref.WeakKeyDictionary[asyncio.subprocess.Process, Guardian] = (
    weakref.WeakKeyDictionary()
)
_BACKGROUND: set[asyncio.Task[None]] = set()


def owner(proc: object) -> Guardian | None:
    """An owned Process keeps its guardian's result for subsequent cleanup calls."""
    if sys.platform != "darwin" or not isinstance(proc, asyncio.subprocess.Process):
        return None
    return _OWNERS.get(proc)


async def _leader_exited(proc: asyncio.subprocess.Process) -> None:
    """Darwin publishes NOTE_EXIT even when an inherited output pipe is still open."""
    if sys.platform != "darwin":
        raise RuntimeError("Darwin process observation requires kqueue")
    if proc.returncode is not None:
        return
    loop = asyncio.get_running_loop()
    try:
        with closing(select.kqueue()) as queue:
            note = select.kevent(
                proc.pid,
                filter=select.KQ_FILTER_PROC,
                flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                fflags=select.KQ_NOTE_EXIT,
            )
            # The guardian still reserves this session ID, so even a leader
            # reaped during registration cannot be mistaken for a new process.
            queue.control([note], 0, 0)
            ready = asyncio.Event()
            loop.add_reader(queue.fileno(), ready.set)
            try:
                await ready.wait()
            finally:
                loop.remove_reader(queue.fileno())
    except ProcessLookupError:
        return
    except (OSError, NotImplementedError):
        # A full descriptor table, or an event loop without add_reader: asyncio
        # sets returncode from the child watcher independently of pipe EOF.
        while proc.returncode is None:  # noqa: ASYNC110 - no exit event is available
            await asyncio.sleep(0.05)


class Guardian:
    """One admitted spawn, including the interval before asyncio exposes its Process."""

    def __init__(self) -> None:
        self._fds: dict[str, int] = {}
        self._stopped = False
        self.proc: asyncio.subprocess.Process | None = None
        self._transports: list[asyncio.ReadTransport] = []
        self._done: asyncio.StreamReader | None = None
        self._cleanup: asyncio.Task[None] | None = None
        self._failure: tuple[int, str] | None = None
        self._discarding: asyncio.Task[None] | None = None
        self._discard_failure: tuple[int, str] | None = None
        self.retire: Callable[[asyncio.subprocess.Process | None], None] = lambda _: None

    def stop(self) -> None:
        self._stopped = True
        # pop claims the descriptor before close: reentrant/concurrent stop cannot
        # close a reused descriptor. The writer is never passed to any child.
        self._close("life_write")

    def _close(self, name: str) -> None:
        fd = self._fds.pop(name, None)
        if fd is not None:
            os.close(fd)

    def _pipes(self) -> None:
        # Daemons may start with standard descriptors closed. Reserve the low
        # numbers until all protocol ends can safely survive subprocess stdio setup.
        ends: dict[str, int] = {}
        try:
            with ExitStack() as standard:
                for name in ("life", "status", "done"):
                    ends[f"{name}_read"], ends[f"{name}_write"] = os.pipe()
                for name, fd in ends.items():
                    while fd < 3:
                        replacement = os.dup(fd)
                        standard.callback(os.close, fd)
                        ends[name] = fd = replacement
                self._fds.update(ends)
        except BaseException:
            for fd in ends.values():
                os.close(fd)
            raise
        if self._stopped:
            self._close("life_write")

    def _close_fds(self) -> None:
        for name in (
            "life_read",
            "life_write",
            "status_read",
            "status_write",
            "done_read",
            "done_write",
        ):
            self._close(name)

    async def _reader(self, name: str) -> asyncio.StreamReader:
        fd = self._fds.pop(name)
        pipe = os.fdopen(fd, "rb", buffering=0)
        reader = asyncio.StreamReader(limit=_STATUS_MAX_BYTES)
        protocol = asyncio.StreamReaderProtocol(reader)
        try:
            transport, _ = await asyncio.get_running_loop().connect_read_pipe(
                lambda: protocol, pipe
            )
        except BaseException:
            pipe.close()
            raise
        self._transports.append(transport)
        return reader

    @staticmethod
    async def _packet(reader: asyncio.StreamReader, cap: int) -> bytes:
        packet = bytearray()
        while True:
            chunk = await reader.read(cap + 1 - len(packet))
            if not chunk:
                return bytes(packet)
            packet.extend(chunk)
            if len(packet) > cap:
                raise OSError(errno.EPROTO, "invalid Darwin guardian packet")

    async def start(
        self, argv: Sequence[str], *, pass_fds: Sequence[int] = (), **kwargs: Any
    ) -> asyncio.subprocess.Process:
        try:
            if self._stopped:
                raise OSError(errno.ECANCELED, "process spawn was stopped")
            self._pipes()
            # A number supplied after its FD was closed might now name one of
            # our new pipes. In particular, passing the lifeline writer on to
            # the tool would let it keep itself alive once its owner stops.
            if any(fd in self._fds.values() for fd in pass_fds):
                raise OSError(errno.EBADF, "an inherited descriptor is closed")
            async with asyncio.timeout(STARTUP_TIMEOUT_S):
                status = await self._reader("status_read")
                self._done = await self._reader("done_read")
                if self._stopped:
                    raise OSError(errno.ECANCELED, "process spawn was stopped")
                try:
                    self.proc = await asyncio.create_subprocess_exec(
                        sys.executable,
                        "-I",
                        "-S",
                        bootstrap.__file__,
                        str(self._fds["life_read"]),
                        str(self._fds["status_write"]),
                        str(self._fds["done_write"]),
                        *argv,
                        pass_fds=(
                            *pass_fds,
                            self._fds["life_read"],
                            self._fds["status_write"],
                            self._fds["done_write"],
                        ),
                        start_new_session=True,
                        **kwargs,
                    )
                    _OWNERS[self.proc] = self
                finally:
                    for name in ("life_read", "status_write", "done_write"):
                        self._close(name)
                packet = await self._packet(status, _STATUS_MAX_BYTES)
                if packet != b"R":
                    failure = _ERROR_PACKET.fullmatch(packet)
                    if failure is not None:
                        code = int(failure[1])
                        if 0 < code <= 2_147_483_647:
                            raise OSError(code, os.strerror(code), argv[0])
                    raise OSError(errno.EPROTO, "Darwin target did not confirm exec")
            return self.proc
        except BaseException:
            self.stop()
            self._close("status_write")
            self._close("done_write")
            # Reap and read done concurrently, including failed target exec.
            # An original startup error/cancellation remains the caller's typed cause.
            try:
                await self.finish(preserve_cancellation=False, discard=self.proc)
            except OSError as failure:
                log.error("Darwin cleanup after failed spawn was not confirmed: %s", failure)
            raise

    async def finish(
        self,
        *,
        preserve_cancellation: bool = True,
        discard: asyncio.subprocess.Process | None = None,
    ) -> None:
        self.stop()
        if self._cleanup is None:
            self._cleanup = asyncio.create_task(self._finish())
        task = self._cleanup
        if discard is not None:
            # An ordinary streaming exit may have completed the group cleanup
            # while buffered output was still the caller's. A later abandonment
            # owns a separate, idempotent disposal of those output pipes.
            if self._discarding is None:
                self._discarding = asyncio.create_task(self._discard(discard, task))
            task = self._discarding
        # Repeated cancellation cannot abandon cleanup. Normal completion still
        # reports a cancellation received here; error unwinds preserve their cause.
        cancelled = False
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                cancelled = True
        task.result()
        if self._failure is not None:
            raise OSError(*self._failure)
        if discard is not None and self._discard_failure is not None:
            raise OSError(*self._discard_failure)
        if cancelled and preserve_cancellation:
            raise asyncio.CancelledError

    async def _discard(self, proc: asyncio.subprocess.Process, cleanup: asyncio.Task[None]) -> None:
        deadline = asyncio.get_running_loop().time() + COMPLETION_TIMEOUT_S
        await cleanup
        try:
            async with asyncio.timeout_at(deadline):
                if proc.stdin is not None:
                    proc.stdin.close()
                for stream in (proc.stdout, proc.stderr):
                    if stream is not None:
                        while await stream.read(64 * 1024):
                            pass
        except TimeoutError:
            self._discard_failure = (errno.ETIMEDOUT, "Darwin tool output disposal timed out")
        except OSError as exc:
            self._discard_failure = (exc.errno or errno.EIO, exc.strerror or str(exc))

    async def _finish(self) -> None:
        proc = self.proc
        try:
            if self._done is None or proc is None:
                return
            async with asyncio.timeout(COMPLETION_TIMEOUT_S):
                if await self._packet(self._done, 1) != b"1":
                    raise OSError(errno.EIO, "Darwin guardian cleanup was not confirmed")
                # ESRCH proves the kernel has reaped the leader. Let asyncio
                # deliver its pending return code without waiting for pipe EOF.
                while proc.returncode is None:  # noqa: ASYNC110 - the exit callback is already due
                    await asyncio.sleep(0)
        except TimeoutError:
            self._failure = (errno.ETIMEDOUT, "Darwin guardian cleanup timed out")
        except OSError as exc:
            # Retain the failure without retaining this frame and the Process
            # through an exception traceback in the weak-key ownership table.
            self._failure = (exc.errno or errno.EIO, exc.strerror or str(exc))
        finally:
            for transport in self._transports:
                transport.close()
            self._transports.clear()
            self._close_fds()
            self.proc = None
            self.retire(proc)

    def release_on_exit(self, proc: asyncio.subprocess.Process) -> None:
        """Release the session of a streaming caller that only awaits Process.wait()."""

        async def watch() -> None:
            try:
                await _leader_exited(proc)
            finally:
                await self.finish()

        task = asyncio.create_task(watch())
        _BACKGROUND.add(task)

        def completed(done: asyncio.Task[None]) -> None:
            _BACKGROUND.discard(done)
            if not done.cancelled() and done.exception() is not None:
                log.error("Darwin guardian cleanup failed: %s", done.exception())

        task.add_done_callback(completed)
