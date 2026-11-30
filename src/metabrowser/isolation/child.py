"""Launch and stop a child that talks through pipes in its own session."""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
from collections.abc import Mapping, Sequence


async def start_pipe_session(
    argv: Sequence[str], *, cwd: str, env: Mapping[str, str], pipe_input: bool
) -> asyncio.subprocess.Process:
    """Start an already selected command without inheriting the caller's session or environment."""

    return await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE if pipe_input else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        cwd=cwd,
        env=env,
        close_fds=True,
        start_new_session=True,
    )


async def stop_pipe_session(process: asyncio.subprocess.Process) -> None:
    """Kill and reap the still-running leader returned by :func:`start_pipe_session`."""

    if process.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)
    await process.wait()
