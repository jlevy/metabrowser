"""Bounded subprocess helpers for installed Metabrowser plugin sidekicks.

Wraps :mod:`metabrowser.git.process`'s process-group spawn and cleanup primitives so
plugins running external CLIs get fixed-argv execution (no shell), ``stdin=DEVNULL``,
colour-disabled environments, hard timeouts, stdout/stderr byte and line caps,
event-log spans, and reliable process-group cancellation on timeout or client
disconnect.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

type ToolErrorCode = Literal[
    "tool_missing",
    "tool_spawn_failed",
    "tool_timeout",
    "tool_output_limit",
    "tool_failed",
]

_READ_CHUNK_BYTES: Final[int] = 64 * 1024
DEFAULT_STDERR_MAX_BYTES: Final[int] = 16 * 1024
DEFAULT_STREAM_LINE_MAX_BYTES: Final[int] = 1024 * 1024
DEFAULT_STREAM_TOTAL_MAX_BYTES: Final[int] = 64 * 1024 * 1024
_DEFAULT_DROPPED_ENV: Final[frozenset[str]] = frozenset({"CLICOLOR_FORCE"})


class ToolExecutionError(Exception):
    """An external CLI failed to spawn, timed out, or exceeded its output budget."""

    def __init__(
        self,
        message: str,
        *,
        code: ToolErrorCode,
        returncode: int | None = None,
        stderr_tail: str = "",
    ) -> None:
        super().__init__(message)
        self.code: ToolErrorCode = code
        self.returncode: int | None = returncode
        self.stderr_tail: str = stderr_tail


@dataclass(frozen=True, slots=True)
class BoundedToolResult:
    """Completed output of a bounded external CLI run."""

    returncode: int
    stdout: bytes
    stderr: bytes


def tool_environment(
    *,
    extra_env: Mapping[str, str] | None = None,
    drop_env: Iterable[str] = (),
) -> dict[str, str]:
    """Return an isolated environment with colour output suppressed."""
    dropped = _DEFAULT_DROPPED_ENV | frozenset(drop_env)
    env = {name: value for name, value in os.environ.items() if name not in dropped}
    env["NO_COLOR"] = "1"
    env["CLICOLOR"] = "0"
    if extra_env:
        env.update(extra_env)
    return env


async def _read_capped(
    stream: asyncio.StreamReader | None,
    limit: int,
    *,
    kept: list[bytes] | None = None,
) -> tuple[bytes, bool]:
    if stream is None:
        return b"", False
    chunks: list[bytes] = [] if kept is None else kept
    total = 0
    overflowed = False
    while chunk := await stream.read(_READ_CHUNK_BYTES):
        total += len(chunk)
        if total > limit:
            overflowed = True
            continue
        chunks.append(chunk)
    return b"".join(chunks), overflowed


def _safe_span_args(args: Sequence[str]) -> list[str]:
    from metabrowser import event_log

    return [event_log.redact_secrets(arg) for arg in args]


async def run_bounded_tool(
    argv: Sequence[str],
    *,
    timeout_s: float,
    max_stdout_bytes: int,
    max_stderr_bytes: int = DEFAULT_STDERR_MAX_BYTES,
    cwd: Path | None = None,
    extra_env: Mapping[str, str] | None = None,
    drop_env: Iterable[str] = (),
    span_name: str | None = None,
    log_args: Sequence[str] | None = None,
) -> BoundedToolResult:
    """Run *argv* with fixed arguments, process-group isolation, and hard caps.

    Returns :class:`BoundedToolResult` on normal completion (including non-zero exits, so
    callers can interpret tool-specific exit codes). Raises :class:`ToolExecutionError` on
    missing binary, spawn failure, timeout, or stdout cap overflow.
    """
    if not argv:
        raise ValueError("argv must not be empty")
    from metabrowser import event_log
    from metabrowser.git.process import (
        complete_process_group,
        spawn_tool,
        terminate_git_process,
    )

    tool_label = span_name or Path(argv[0]).name
    env = tool_environment(extra_env=extra_env, drop_env=drop_env)
    attrs: dict[str, object] = {
        "args": _safe_span_args(log_args if log_args is not None else argv[1:]),
        "timeout_s": timeout_s,
    }
    with event_log.span("subprocess", tool_label, attrs=attrs) as span:
        try:
            proc = await spawn_tool(
                argv,
                own_group=os.name == "posix",
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
            )
        except FileNotFoundError as exc:
            span.note_failure("missing", exc.strerror or "not found")
            raise ToolExecutionError(
                f"{tool_label} executable was not found",
                code="tool_missing",
            ) from exc
        except OSError as exc:
            reason = exc.strerror or type(exc).__name__
            span.set(spawn_error=reason)
            span.note_failure("spawn", reason)
            raise ToolExecutionError(
                f"could not run {tool_label}",
                code="tool_spawn_failed",
            ) from exc

        printed: list[bytes] = []
        complained: list[bytes] = []
        stdout_task = asyncio.ensure_future(
            _read_capped(proc.stdout, max_stdout_bytes, kept=printed)
        )
        stderr_task = asyncio.ensure_future(
            _read_capped(proc.stderr, max_stderr_bytes, kept=complained)
        )
        try:
            (stdout, overflowed), (stderr, _), returncode = await asyncio.wait_for(
                asyncio.gather(stdout_task, stderr_task, proc.wait()),
                timeout=timeout_s,
            )
        except TimeoutError:
            stdout_task.cancel()
            stderr_task.cancel()
            await terminate_git_process(proc, preserve_error=True)
            tail = event_log.stderr_tail(b"".join(complained))
            span.end(
                "timeout",
                stdout_bytes=sum(len(chunk) for chunk in printed),
                stderr_tail=tail,
            )
            raise ToolExecutionError(
                f"{tool_label} did not finish within {timeout_s:g} s",
                code="tool_timeout",
                stderr_tail=tail,
            ) from None
        except BaseException:
            stdout_task.cancel()
            stderr_task.cancel()
            await terminate_git_process(proc, preserve_error=True)
            raise

        try:
            await complete_process_group(proc)
        except OSError as exc:
            raise ToolExecutionError(
                f"could not confirm {tool_label} process cleanup",
                code="tool_failed",
            ) from exc

        span.stop()
        span.set(exit=returncode, stdout_bytes=len(stdout))
        if overflowed:
            tail = event_log.stderr_tail(stderr)
            span.note_failure("output_limit", f"exceeded {max_stdout_bytes} bytes")
            raise ToolExecutionError(
                f"{tool_label} wrote more than {max_stdout_bytes} bytes",
                code="tool_output_limit",
                returncode=returncode,
                stderr_tail=tail,
            )
        if returncode != 0:
            span.note_failure("exit", event_log.stderr_tail(stderr))
        return BoundedToolResult(returncode=returncode, stdout=stdout, stderr=stderr)


async def stream_bounded_tool_lines(
    argv: Sequence[str],
    *,
    on_line: Callable[[bytes], None],
    timeout_s: float,
    max_lines: int,
    max_line_bytes: int = DEFAULT_STREAM_LINE_MAX_BYTES,
    max_total_bytes: int = DEFAULT_STREAM_TOTAL_MAX_BYTES,
    max_stderr_bytes: int = DEFAULT_STDERR_MAX_BYTES,
    cwd: Path | None = None,
    extra_env: Mapping[str, str] | None = None,
    drop_env: Iterable[str] = (),
    span_name: str | None = None,
    log_args: Sequence[str] | None = None,
) -> tuple[int, bytes]:
    """Stream stdout lines from *argv* incrementally with hard time, line, and byte bounds.

    Reads chunks rather than ``StreamReader.readline()`` so long lines up to
    *max_line_bytes* never fail on asyncio's 64 KiB internal buffer limit. Invokes
    *on_line* with each non-empty line (without trailing ``\\r``/``\\n``). Kills and reaps
    the entire process group on timeout, cancellation, limit overflow, or callback error.
    """
    if not argv:
        raise ValueError("argv must not be empty")
    from metabrowser import event_log
    from metabrowser.git.process import (
        complete_process_group,
        spawn_tool,
        terminate_git_process,
    )

    tool_label = span_name or Path(argv[0]).name
    env = tool_environment(extra_env=extra_env, drop_env=drop_env)
    attrs: dict[str, object] = {
        "args": _safe_span_args(log_args if log_args is not None else argv[1:]),
        "timeout_s": timeout_s,
        "max_lines": max_lines,
    }
    with event_log.span("subprocess", tool_label, attrs=attrs) as span:
        try:
            proc = await spawn_tool(
                argv,
                own_group=os.name == "posix",
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
            )
        except FileNotFoundError as exc:
            span.note_failure("missing", exc.strerror or "not found")
            raise ToolExecutionError(
                f"{tool_label} executable was not found",
                code="tool_missing",
            ) from exc
        except OSError as exc:
            reason = exc.strerror or type(exc).__name__
            span.set(spawn_error=reason)
            span.note_failure("spawn", reason)
            raise ToolExecutionError(
                f"could not run {tool_label}",
                code="tool_spawn_failed",
            ) from exc

        complained: list[bytes] = []
        stderr_task = asyncio.ensure_future(
            _read_capped(proc.stderr, max_stderr_bytes, kept=complained)
        )
        line_count = 0
        total_bytes = 0

        async def _consume_stdout() -> None:
            nonlocal line_count, total_bytes
            stream = proc.stdout
            if stream is None:
                return
            buf = bytearray()
            while chunk := await stream.read(_READ_CHUNK_BYTES):
                total_bytes += len(chunk)
                if total_bytes > max_total_bytes:
                    raise ToolExecutionError(
                        f"{tool_label} wrote more than {max_total_bytes} bytes",
                        code="tool_output_limit",
                    )
                buf.extend(chunk)
                start = 0
                while True:
                    nl = buf.find(b"\n", start)
                    if nl < 0:
                        break
                    line_len = nl - start
                    if line_len > max_line_bytes:
                        raise ToolExecutionError(
                            f"{tool_label} emitted a line exceeding {max_line_bytes} bytes",
                            code="tool_output_limit",
                        )
                    raw_line = bytes(buf[start:nl]).rstrip(b"\r")
                    start = nl + 1
                    if raw_line:
                        line_count += 1
                        if line_count > max_lines:
                            raise ToolExecutionError(
                                f"{tool_label} emitted more than {max_lines} lines",
                                code="tool_output_limit",
                            )
                        on_line(raw_line)
                if start > 0:
                    del buf[:start]
                if len(buf) > max_line_bytes:
                    raise ToolExecutionError(
                        f"{tool_label} emitted a line exceeding {max_line_bytes} bytes",
                        code="tool_output_limit",
                    )
            if buf:
                if len(buf) > max_line_bytes:
                    raise ToolExecutionError(
                        f"{tool_label} emitted a line exceeding {max_line_bytes} bytes",
                        code="tool_output_limit",
                    )
                raw_line = bytes(buf).rstrip(b"\r")
                if raw_line:
                    line_count += 1
                    if line_count > max_lines:
                        raise ToolExecutionError(
                            f"{tool_label} emitted more than {max_lines} lines",
                            code="tool_output_limit",
                        )
                    on_line(raw_line)

        stdout_task = asyncio.ensure_future(_consume_stdout())
        try:
            _, (stderr, _), returncode = await asyncio.wait_for(
                asyncio.gather(stdout_task, stderr_task, proc.wait()),
                timeout=timeout_s,
            )
        except TimeoutError:
            stdout_task.cancel()
            stderr_task.cancel()
            await terminate_git_process(proc, preserve_error=True)
            tail = event_log.stderr_tail(b"".join(complained))
            span.end(
                "timeout",
                stdout_bytes=total_bytes,
                stdout_lines=line_count,
                stderr_tail=tail,
            )
            raise ToolExecutionError(
                f"{tool_label} did not finish within {timeout_s:g} s",
                code="tool_timeout",
                stderr_tail=tail,
            ) from None
        except ToolExecutionError as exc:
            stdout_task.cancel()
            stderr_task.cancel()
            await terminate_git_process(proc, preserve_error=True)
            tail = event_log.stderr_tail(b"".join(complained))
            span.note_failure(exc.code, str(exc))
            raise ToolExecutionError(
                str(exc),
                code=exc.code,
                returncode=exc.returncode,
                stderr_tail=tail,
            ) from None
        except BaseException:
            stdout_task.cancel()
            stderr_task.cancel()
            await terminate_git_process(proc, preserve_error=True)
            raise

        try:
            await complete_process_group(proc)
        except OSError as exc:
            raise ToolExecutionError(
                f"could not confirm {tool_label} process cleanup",
                code="tool_failed",
            ) from exc

        span.stop()
        span.set(exit=returncode, stdout_bytes=total_bytes, stdout_lines=line_count)
        if returncode != 0:
            span.note_failure("exit", event_log.stderr_tail(stderr))
        return returncode, stderr


__all__ = [
    "DEFAULT_STDERR_MAX_BYTES",
    "DEFAULT_STREAM_LINE_MAX_BYTES",
    "DEFAULT_STREAM_TOTAL_MAX_BYTES",
    "BoundedToolResult",
    "ToolErrorCode",
    "ToolExecutionError",
    "run_bounded_tool",
    "stream_bounded_tool_lines",
    "tool_environment",
]
