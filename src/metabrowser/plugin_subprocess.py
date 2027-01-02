"""Bounded subprocess helpers for installed Metabrowser plugin sidekicks.

Wraps :mod:`metabrowser.git.process`'s process-group spawn and cleanup primitives so
plugins running external CLIs get fixed-argv execution (no shell), ``stdin=DEVNULL``,
colour-disabled environments, hard timeouts, stdout/stderr byte and line caps,
event-log spans, and reliable process-group cancellation on timeout or client
disconnect.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import subprocess
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final, Literal

if TYPE_CHECKING:
    from metabrowser.external_tools import ExternalToolRegistry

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
    on_line: Callable[[bytes], None] | None = None,
    max_line_bytes: int = DEFAULT_STREAM_LINE_MAX_BYTES,
) -> tuple[bytes, bool]:
    if stream is None:
        return b"", False
    chunks: list[bytes] = [] if kept is None else kept
    total = 0
    overflowed = False
    line_buf = bytearray()
    discarding_line = False
    while chunk := await stream.read(_READ_CHUNK_BYTES):
        total += len(chunk)
        if total > limit:
            overflowed = True
        else:
            chunks.append(chunk)
        if on_line is None:
            continue
        start = 0
        chunk_len = len(chunk)
        while start < chunk_len:
            nl = chunk.find(b"\n", start)
            if nl < 0:
                tail = chunk[start:]
                if not discarding_line:
                    if len(line_buf) + len(tail) > max_line_bytes:
                        line_buf.clear()
                        discarding_line = True
                    else:
                        line_buf.extend(tail)
                break
            segment = chunk[start:nl]
            start = nl + 1
            if discarding_line:
                discarding_line = False
                continue
            if len(line_buf) + len(segment) > max_line_bytes:
                line_buf.clear()
                continue
            if line_buf:
                line_buf.extend(segment)
                raw_line = bytes(line_buf).rstrip(b"\r")
                line_buf.clear()
            else:
                raw_line = segment.rstrip(b"\r")
            if raw_line:
                on_line(raw_line)
    if on_line is not None and not discarding_line and line_buf:
        raw_line = bytes(line_buf).rstrip(b"\r")
        if raw_line:
            on_line(raw_line)
    return b"".join(chunks), overflowed


async def _drain_cancelled(*tasks: asyncio.Task[object]) -> None:
    for task in tasks:
        if not task.done():
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task


def _redact_paths(text: str, paths: Sequence[Path | str | None]) -> str:
    """Replace host paths in *text* longest-first with ``<root>``."""
    if not text or not paths:
        return text
    candidates = sorted({str(p) for p in paths if p}, key=len, reverse=True)
    redacted = text
    for raw in candidates:
        if raw in redacted:
            redacted = redacted.replace(raw, "<root>")
    return redacted


def _redacted_stderr_tail(data: bytes, redact_paths: Sequence[Path | str | None]) -> str:
    from metabrowser import event_log

    if not redact_paths:
        return event_log.stderr_tail(data)
    decoded = data[-4 * event_log.MAX_TEXT_CHARS :].decode("utf-8", errors="replace")
    return event_log.redact(_redact_paths(decoded, redact_paths))


def _safe_span_args(
    args: Sequence[str],
    *,
    redact_paths: Sequence[Path | str | None] = (),
) -> list[str]:
    from metabrowser import event_log

    if redact_paths:
        return [event_log.redact_secrets(_redact_paths(arg, redact_paths)) for arg in args]
    return [event_log.redact_secrets(arg) for arg in args]


def _resolve_plugin_name(
    registry: ExternalToolRegistry,
    tool_id: str,
    plugin_name: str | None,
) -> str | None:
    if plugin_name:
        return plugin_name
    try:
        _binding, plugins = registry._get_binding_and_plugins(tool_id)  # pyright: ignore[reportPrivateUsage]
    except KeyError:
        return None
    return plugins[0] if len(plugins) == 1 else None


def _prepare_plugin_cli(
    tool_id: str,
    *,
    plugin_name: str | None,
    executable: str | None,
    meter_channel: Literal["tool", "api", "git_sync"] | None,
) -> tuple[ExternalToolRegistry, str, dict[str, object]]:
    from metabrowser.external_tools import external_tool_registry

    registry = external_tool_registry()
    spec = registry.get_spec(tool_id, plugin_name=plugin_name)
    resolved_exe = (
        executable
        if executable is not None
        else shutil.which(spec.binary if spec is not None else tool_id)
    )
    if not resolved_exe:
        reason = f"{tool_id} executable was not found"
        registry.note_tool_failure(tool_id, reason)
        raise ToolExecutionError(reason, code="tool_missing")
    resolved_channel: Literal["tool", "api", "git_sync"] = (
        meter_channel
        if meter_channel is not None
        else (spec.meter_channel if spec is not None else "tool")
    )
    extra_attrs: dict[str, object] = {
        "tool": tool_id,
        "traffic": resolved_channel,
        "provider": tool_id,
    }
    resolved_plugin = _resolve_plugin_name(registry, tool_id, plugin_name)
    if resolved_plugin is not None:
        extra_attrs["plugin"] = resolved_plugin
    return registry, resolved_exe, extra_attrs


async def _run_bounded_tool_impl(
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
    on_stderr_line: Callable[[bytes], None] | None = None,
    extra_attrs: Mapping[str, object] | None = None,
    timing_tool_id: str | None = None,
    redact_paths: Sequence[Path | str | None] = (),
) -> BoundedToolResult:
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
        "args": _safe_span_args(
            log_args if log_args is not None else argv[1:],
            redact_paths=redact_paths,
        ),
        "timeout_s": timeout_s,
    }
    if extra_attrs:
        attrs.update(extra_attrs)
    with contextlib.ExitStack() as stack:
        if timing_tool_id is not None:
            from metabrowser import server_timing

            stack.enter_context(server_timing.phase(timing_tool_id))
        span = stack.enter_context(event_log.span("subprocess", tool_label, attrs=attrs))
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

        if timing_tool_id is not None:
            from metabrowser import server_timing

            server_timing.tool_process_started(timing_tool_id)

        printed: list[bytes] = []
        complained: list[bytes] = []
        stdout_task = asyncio.ensure_future(
            _read_capped(proc.stdout, max_stdout_bytes, kept=printed)
        )
        stderr_task = asyncio.ensure_future(
            _read_capped(
                proc.stderr,
                max_stderr_bytes,
                kept=complained,
                on_line=on_stderr_line,
            )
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
            await _drain_cancelled(stdout_task, stderr_task)
            tail = _redacted_stderr_tail(b"".join(complained), redact_paths)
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
            await _drain_cancelled(stdout_task, stderr_task)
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
            tail = _redacted_stderr_tail(stderr, redact_paths)
            span.note_failure("output_limit", f"exceeded {max_stdout_bytes} bytes")
            raise ToolExecutionError(
                f"{tool_label} wrote more than {max_stdout_bytes} bytes",
                code="tool_output_limit",
                returncode=returncode,
                stderr_tail=tail,
            )
        if returncode != 0:
            span.note_failure("exit", _redacted_stderr_tail(stderr, redact_paths))
        return BoundedToolResult(returncode=returncode, stdout=stdout, stderr=stderr)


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
    on_stderr_line: Callable[[bytes], None] | None = None,
) -> BoundedToolResult:
    """Run *argv* with fixed arguments, process-group isolation, and hard caps.

    Returns :class:`BoundedToolResult` on normal completion (including non-zero exits, so
    callers can interpret tool-specific exit codes). Raises :class:`ToolExecutionError` on
    missing binary, spawn failure, timeout, or stdout cap overflow.
    """
    return await _run_bounded_tool_impl(
        argv,
        timeout_s=timeout_s,
        max_stdout_bytes=max_stdout_bytes,
        max_stderr_bytes=max_stderr_bytes,
        cwd=cwd,
        extra_env=extra_env,
        drop_env=drop_env,
        span_name=span_name,
        log_args=log_args,
        on_stderr_line=on_stderr_line,
    )


async def run_plugin_cli(
    tool_id: str,
    args: Sequence[str],
    *,
    plugin_name: str | None = None,
    executable: str | None = None,
    timeout_s: float,
    max_stdout_bytes: int,
    max_stderr_bytes: int = DEFAULT_STDERR_MAX_BYTES,
    cwd: Path | None = None,
    extra_env: Mapping[str, str] | None = None,
    drop_env: Iterable[str] = (),
    span_name: str | None = None,
    log_args: Sequence[str] | None = None,
    redact_paths: Sequence[Path | str | None] = (),
    on_stderr_line: Callable[[bytes], None] | None = None,
    meter_channel: Literal["tool", "api", "git_sync"] | None = None,
) -> BoundedToolResult:
    """Run a declared plugin external CLI with telemetry, ``Server-Timing``, and health reporting."""
    registry, resolved_exe, extra_attrs = _prepare_plugin_cli(
        tool_id,
        plugin_name=plugin_name,
        executable=executable,
        meter_channel=meter_channel,
    )
    try:
        result = await _run_bounded_tool_impl(
            [resolved_exe, *args],
            timeout_s=timeout_s,
            max_stdout_bytes=max_stdout_bytes,
            max_stderr_bytes=max_stderr_bytes,
            cwd=cwd,
            extra_env=extra_env,
            drop_env=drop_env,
            span_name=span_name or tool_id,
            log_args=log_args if log_args is not None else args,
            on_stderr_line=on_stderr_line,
            extra_attrs=extra_attrs,
            timing_tool_id=tool_id,
            redact_paths=redact_paths,
        )
    except ToolExecutionError as exc:
        reason = _redact_paths(exc.stderr_tail or str(exc), redact_paths)
        registry.note_tool_failure(tool_id, reason)
        raise
    if result.returncode == 0:
        registry.note_tool_success(tool_id)
    else:
        tail = _redacted_stderr_tail(result.stderr, redact_paths)
        reason = (
            f"{tool_id} exited {result.returncode}: {tail}"
            if tail
            else f"{tool_id} exited {result.returncode}"
        )
        registry.note_tool_failure(tool_id, reason)
    return result


async def _stream_bounded_tool_lines_impl(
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
    on_stderr_line: Callable[[bytes], None] | None = None,
    extra_attrs: Mapping[str, object] | None = None,
    timing_tool_id: str | None = None,
    redact_paths: Sequence[Path | str | None] = (),
) -> tuple[int, bytes]:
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
        "args": _safe_span_args(
            log_args if log_args is not None else argv[1:],
            redact_paths=redact_paths,
        ),
        "timeout_s": timeout_s,
        "max_lines": max_lines,
    }
    if extra_attrs:
        attrs.update(extra_attrs)
    with contextlib.ExitStack() as stack:
        if timing_tool_id is not None:
            from metabrowser import server_timing

            stack.enter_context(server_timing.phase(timing_tool_id))
        span = stack.enter_context(event_log.span("subprocess", tool_label, attrs=attrs))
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

        if timing_tool_id is not None:
            from metabrowser import server_timing

            server_timing.tool_process_started(timing_tool_id)

        complained: list[bytes] = []
        stderr_task = asyncio.ensure_future(
            _read_capped(
                proc.stderr,
                max_stderr_bytes,
                kept=complained,
                on_line=on_stderr_line,
            )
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
            await _drain_cancelled(stdout_task, stderr_task)
            tail = _redacted_stderr_tail(b"".join(complained), redact_paths)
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
            await _drain_cancelled(stdout_task, stderr_task)
            tail = _redacted_stderr_tail(b"".join(complained), redact_paths)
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
            await _drain_cancelled(stdout_task, stderr_task)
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
            span.note_failure("exit", _redacted_stderr_tail(stderr, redact_paths))
        return returncode, stderr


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
    on_stderr_line: Callable[[bytes], None] | None = None,
) -> tuple[int, bytes]:
    """Stream stdout lines from *argv* incrementally with hard time, line, and byte bounds.

    Reads chunks rather than ``StreamReader.readline()`` so long lines up to
    *max_line_bytes* never fail on asyncio's 64 KiB internal buffer limit. Invokes
    *on_line* with each non-empty line (without trailing ``\\r``/``\\n``). Kills and reaps
    the entire process group on timeout, cancellation, limit overflow, or callback error.
    """
    return await _stream_bounded_tool_lines_impl(
        argv,
        on_line=on_line,
        timeout_s=timeout_s,
        max_lines=max_lines,
        max_line_bytes=max_line_bytes,
        max_total_bytes=max_total_bytes,
        max_stderr_bytes=max_stderr_bytes,
        cwd=cwd,
        extra_env=extra_env,
        drop_env=drop_env,
        span_name=span_name,
        log_args=log_args,
        on_stderr_line=on_stderr_line,
    )


async def stream_plugin_cli_lines(
    tool_id: str,
    args: Sequence[str],
    *,
    on_line: Callable[[bytes], None],
    plugin_name: str | None = None,
    executable: str | None = None,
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
    redact_paths: Sequence[Path | str | None] = (),
    on_stderr_line: Callable[[bytes], None] | None = None,
    meter_channel: Literal["tool", "api", "git_sync"] | None = None,
) -> tuple[int, bytes]:
    """Stream stdout lines from a declared plugin CLI with telemetry, timing, and health tracking."""
    registry, resolved_exe, extra_attrs = _prepare_plugin_cli(
        tool_id,
        plugin_name=plugin_name,
        executable=executable,
        meter_channel=meter_channel,
    )
    try:
        returncode, stderr = await _stream_bounded_tool_lines_impl(
            [resolved_exe, *args],
            on_line=on_line,
            timeout_s=timeout_s,
            max_lines=max_lines,
            max_line_bytes=max_line_bytes,
            max_total_bytes=max_total_bytes,
            max_stderr_bytes=max_stderr_bytes,
            cwd=cwd,
            extra_env=extra_env,
            drop_env=drop_env,
            span_name=span_name or tool_id,
            log_args=log_args if log_args is not None else args,
            on_stderr_line=on_stderr_line,
            extra_attrs=extra_attrs,
            timing_tool_id=tool_id,
            redact_paths=redact_paths,
        )
    except ToolExecutionError as exc:
        reason = _redact_paths(exc.stderr_tail or str(exc), redact_paths)
        registry.note_tool_failure(tool_id, reason)
        raise
    if returncode == 0:
        registry.note_tool_success(tool_id)
    else:
        tail = _redacted_stderr_tail(stderr, redact_paths)
        reason = (
            f"{tool_id} exited {returncode}: {tail}" if tail else f"{tool_id} exited {returncode}"
        )
        registry.note_tool_failure(tool_id, reason)
    return returncode, stderr


async def stream_bounded_tool_tokens(
    argv: Sequence[str],
    *,
    delimiter: bytes = b"\x00",
    on_token: Callable[[bytes], None],
    timeout_s: float,
    max_tokens: int,
    max_token_bytes: int = DEFAULT_STREAM_LINE_MAX_BYTES,
    max_total_bytes: int = DEFAULT_STREAM_TOTAL_MAX_BYTES,
    max_stderr_bytes: int = DEFAULT_STDERR_MAX_BYTES,
    cwd: Path | None = None,
    extra_env: Mapping[str, str] | None = None,
    drop_env: Iterable[str] = (),
    span_name: str | None = None,
    log_args: Sequence[str] | None = None,
    on_stderr_line: Callable[[bytes], None] | None = None,
    skip_empty: bool = True,
) -> tuple[int, bytes]:
    """Stream *delimiter*-separated stdout tokens from *argv* with hard time and size bounds.

    Reads 64 KiB chunks so large tokens up to *max_token_bytes* never hit asyncio's
    internal ``StreamReader`` line limit. Kills and reaps the entire process group on
    timeout, cancellation, limit overflow, or callback error.
    """
    if not argv:
        raise ValueError("argv must not be empty")
    if not delimiter:
        raise ValueError("delimiter must not be empty")
    if max_tokens < 0:
        raise ValueError("max_tokens must be non-negative")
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
        "max_tokens": max_tokens,
    }
    delim_len = len(delimiter)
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
            _read_capped(
                proc.stderr,
                max_stderr_bytes,
                kept=complained,
                on_line=on_stderr_line,
            )
        )
        token_count = 0
        total_bytes = 0

        async def _consume_stdout() -> None:
            nonlocal token_count, total_bytes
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
                    pos = buf.find(delimiter, start)
                    if pos < 0:
                        break
                    token_len = pos - start
                    if token_len > max_token_bytes:
                        raise ToolExecutionError(
                            f"{tool_label} emitted a token exceeding {max_token_bytes} bytes",
                            code="tool_output_limit",
                        )
                    raw_token = bytes(buf[start:pos])
                    start = pos + delim_len
                    if raw_token or not skip_empty:
                        token_count += 1
                        if token_count > max_tokens:
                            raise ToolExecutionError(
                                f"{tool_label} emitted more than {max_tokens} tokens",
                                code="tool_output_limit",
                            )
                        on_token(raw_token)
                if start > 0:
                    del buf[:start]
                if len(buf) > max_token_bytes:
                    raise ToolExecutionError(
                        f"{tool_label} emitted a token exceeding {max_token_bytes} bytes",
                        code="tool_output_limit",
                    )
            if buf:
                if len(buf) > max_token_bytes:
                    raise ToolExecutionError(
                        f"{tool_label} emitted a token exceeding {max_token_bytes} bytes",
                        code="tool_output_limit",
                    )
                raw_token = bytes(buf)
                if raw_token or not skip_empty:
                    token_count += 1
                    if token_count > max_tokens:
                        raise ToolExecutionError(
                            f"{tool_label} emitted more than {max_tokens} tokens",
                            code="tool_output_limit",
                        )
                    on_token(raw_token)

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
            await _drain_cancelled(stdout_task, stderr_task)
            tail = event_log.stderr_tail(b"".join(complained))
            span.end(
                "timeout",
                stdout_bytes=total_bytes,
                stdout_tokens=token_count,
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
            await _drain_cancelled(stdout_task, stderr_task)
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
            await _drain_cancelled(stdout_task, stderr_task)
            raise

        try:
            await complete_process_group(proc)
        except OSError as exc:
            raise ToolExecutionError(
                f"could not confirm {tool_label} process cleanup",
                code="tool_failed",
            ) from exc

        span.stop()
        span.set(exit=returncode, stdout_bytes=total_bytes, stdout_tokens=token_count)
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
    "run_plugin_cli",
    "stream_bounded_tool_lines",
    "stream_bounded_tool_tokens",
    "stream_plugin_cli_lines",
    "tool_environment",
]
