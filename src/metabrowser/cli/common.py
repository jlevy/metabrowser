"""Helpers shared by the metab CLI modes (serve, walk, remote, plugins).

Log-level plumbing, the root a path opens, served-path containment checks,
and broken-pipe handling live here so :mod:`metabrowser.cli.main` and the per-mode
implementation modules can share them without import cycles.
"""

from __future__ import annotations

import contextlib
import copy
import logging
import os
import threading
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, NoReturn, TextIO

import typer

from metabrowser.errors import CLIError
from metabrowser.settings import ANSWERED_LOG_KEY, VALID_LOG_LEVELS


def validate_log_level(value: str | None) -> str:
    """Click callback: normalize ``--log-level`` to upper case or reject it."""
    if not value:
        return ""
    upper = value.upper()
    if upper not in VALID_LOG_LEVELS:
        raise typer.BadParameter(f"must be one of {', '.join(VALID_LOG_LEVELS)}")
    return upper


def apply_log_level(level: str | None) -> None:
    """Export ``METABROWSER_LOG_LEVEL`` so the logging setup at server
    import (``server._setup_perf_logging``) and the walk mode pick
    up the requested verbosity. ``--log-level debug`` is the general
    knob for tracing the walker (for example, every ``rewalk_subtree``
    target and its resolved path) without a feature-specific flag.
    """

    # ``isinstance str`` guard: when a mode implementation is invoked as a
    # plain function (some tests do this) rather than through Typer, unpassed
    # options can arrive as sentinels instead of resolved strings. Treat
    # anything non-string / empty as "no level set".
    if not isinstance(level, str) or not level:
        return
    upper = level.upper()
    if upper not in VALID_LOG_LEVELS:
        raise CLIError(
            f"invalid --log-level {level!r}; expected one of {', '.join(VALID_LOG_LEVELS)}"
        )
    os.environ["METABROWSER_LOG_LEVEL"] = upper


@dataclass(frozen=True, slots=True)
class LocalOpen:
    """The root a path opens, and where in it the page lands."""

    root: Path
    """The folder a server serves, resolved."""
    place: Path | None
    """The file or folder named inside :attr:`root`, or ``None`` when it is the root."""


def resolve_local_open(path: Path) -> LocalOpen:
    """The open root of *path*: the one rule a serve and ``--recent-add`` both ask.

    Today a folder opens as itself and a file opens the folder that holds it, with
    symbolic links resolved, which is what ``metab PATH`` has always served. The
    open-modes design (``docs/project/architecture/arch-open-modes.md``) replaces this
    with a resolver that opens the enclosing repository's root under its guards (bead
    ``mb-2wfk``). That change replaces this function's body, and the server and the
    recent targets list follow it, since neither decides a root itself. A path that is
    neither a folder nor a file is a :class:`CLIError`.
    """

    resolved = path.expanduser().resolve()
    if resolved.is_file():
        return LocalOpen(resolved.parent, resolved)
    if not resolved.is_dir():
        raise CLIError(f"{resolved} is not a directory")
    return LocalOpen(resolved, None)


def validate_contained_path(root: Path, requested: str) -> Path:
    """Require a requested path to exist within the resolved root."""
    target = (root / requested).resolve()
    if not target.is_relative_to(root):
        raise CLIError(f"--path target is outside the served root: {requested}")
    if not target.exists():
        raise CLIError(f"--path target does not exist: {target}")
    return target


class PipeTrackingStream:
    """Delegate a text stream while recording downstream pipe closure."""

    def __init__(self, stream: TextIO) -> None:
        self.stream = stream
        self.broken_pipe = False

    def write(self, data: str) -> int:
        try:
            return self.stream.write(data)
        except BrokenPipeError:
            self.broken_pipe = True
            raise

    def flush(self) -> None:
        try:
            self.stream.flush()
        except BrokenPipeError:
            self.broken_pipe = True
            raise

    def __getattr__(self, name: str) -> Any:
        return getattr(self.stream, name)


# Whether each descriptor a stop notice made nonblocking was blocking before the first
# notice did, which :func:`exit_after_notices` puts back. Recorded once, by the first
# notice, so a stop that begins while another has the flag set never takes that for the
# original. The lock is re-entrant, for a stop in a signal handler on a thread already
# holding it; no holder keeps it for long, except one that exits while holding it.
_NOTICE_BLOCKING: dict[int, bool] = {}
_NOTICE_LOCK: Final = threading.RLock()


def write_notice_now_or_never(fd: int, notice: bytes) -> None:
    """Write a stop notice to *fd* if it can be written now, and skip it otherwise.

    For a stop that ends in :func:`exit_after_notices`, from a signal handler or another
    thread. A raw ``os.write`` takes no Python lock the interrupted thread may hold, but
    on a full pipe whose reader has stopped reading it waits for good, and the stop with
    it. So the write is made with ``O_NONBLOCK``, and a notice that does not fit is
    dropped. A notice is short, so the write is all or nothing on a pipe. Any error just
    means there is no notice.

    ``O_NONBLOCK`` belongs to the open file, not to the descriptor: a duplicate shares
    it, and so may other processes, such as the parent or a shell on the same terminal.
    It stays set until the stop exits, which puts back what the first notice found. Put
    back sooner, it could leave another stop's notice to wait on the full pipe after
    all, and a stop that exits before another restores would leave it set for good.
    """

    with _NOTICE_LOCK:
        try:
            if fd not in _NOTICE_BLOCKING:
                _NOTICE_BLOCKING[fd] = os.get_blocking(fd)
            os.set_blocking(fd, False)
        except OSError:
            return
    with contextlib.suppress(OSError):
        os.write(fd, notice)


def exit_after_notices(status: int) -> NoReturn:
    """End the process at once with *status*, leaving each notice's descriptor as found.

    ``os._exit`` runs with the lock held, so no notice on another thread can set the
    flag again between the restoring and the end. A stop in a signal handler on this
    same thread re-enters the lock and does the same, and exits first.
    """

    with _NOTICE_LOCK:
        for fd, was_blocking in _NOTICE_BLOCKING.items():
            with contextlib.suppress(OSError):
                os.set_blocking(fd, was_blocking)
        _NOTICE_BLOCKING.clear()
        os._exit(status)


def silence_broken_pipe(stream: TextIO) -> None:
    """Redirect a closed standard stream before interpreter finalization."""
    try:
        stream_fd = stream.fileno()
        null_fd = os.open(os.devnull, os.O_WRONLY)
    except (AttributeError, OSError):
        return
    try:
        os.dup2(null_fd, stream_fd)
    finally:
        os.close(null_fd)


class _AnnouncedStreamHandler(logging.StreamHandler[TextIO]):
    """A stream handler that tells its owner a record is about to be written."""

    def __init__(self, before_record: Callable[[], None]) -> None:
        super().__init__()
        self._before_record = before_record

    def emit(self, record: logging.LogRecord) -> None:
        self._before_record()
        super().emit(record)


@contextmanager
def cli_logging(before_record: Callable[[], None] | None = None) -> Generator[None]:
    """Scope a stderr handler to one CLI command that does not import the server.

    Attach the handler at the configured level so ``--walk --log-level debug``
    prints walker traces and an acquisition prints Git's own failure text.
    Mirrors ``server._setup_perf_logging`` but stays lightweight (no
    server/plugin import). Restore process-global logger state so repeated
    in-process commands never retain a closed standard-error stream.

    *before_record* is called before each record is written, for a command that
    keeps a line of its own on the terminal and has to end it first.
    """

    # ``getattr(logging, name)`` would accept any module attribute, so a
    # name like ``BASIC_FORMAT`` returned a format string that ``setLevel``
    # then rejected. Check membership first: an unknown value is INFO.
    level_name = os.environ.get("METABROWSER_LOG_LEVEL", "INFO").upper()
    if level_name not in VALID_LOG_LEVELS:
        level_name = "INFO"
    level = getattr(logging, level_name, logging.INFO)
    logger = logging.getLogger("metabrowser")
    previous_level = logger.level
    previous_propagate = logger.propagate
    handler: logging.StreamHandler[TextIO] = (
        logging.StreamHandler() if before_record is None else _AnnouncedStreamHandler(before_record)
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(name)s | %(message)s", datefmt="%H:%M:%S")
    )
    logger.setLevel(level)
    logger.addHandler(handler)
    logger.propagate = False
    try:
        yield
    finally:
        logger.removeHandler(handler)
        handler.close()
        logger.setLevel(previous_level)
        logger.propagate = previous_propagate


def maybe_cli_logging(
    before_record: Callable[[], None] | None = None,
) -> AbstractContextManager[None]:
    """:func:`cli_logging` when a log level was requested, else nothing.

    For CLI stages that run before the server module attaches its own handler, so an
    explicit ``--log-level debug`` prints what those stages log.
    """

    if os.environ.get("METABROWSER_LOG_LEVEL"):
        return cli_logging(before_record)
    return nullcontext()


class _CommandConsoleFormatter(logging.Formatter):
    """A record as a command's console shows it, laid out by the handler's own formatter.

    A record that carries ``ANSWERED_LOG_KEY`` (``settings.py``) records a condition the
    application gave a typed answer of its own, such as an inventory read it answered
    with a typed 503, and the command states that answer itself, in its ``Error:`` line
    and exit status (``docs/command-line.md``). So the console shows such a record as its
    line, naming the exception it carries, and leaves the traceback to ``--log-level
    debug``. Every other record shows as the handler's own formatter lays it out,
    traceback and all, so no other diagnostic loses anything. The record itself is not
    changed, so every other handler still gets the traceback.
    """

    def __init__(self, inner: logging.Formatter | None, logger: logging.Logger) -> None:
        super().__init__()
        self._inner = inner if inner is not None else logging.Formatter()
        self._logger = logger

    def format(self, record: logging.LogRecord) -> str:
        answered = getattr(record, ANSWERED_LOG_KEY, None) is not None
        if not answered or not record.exc_info or self._logger.isEnabledFor(logging.DEBUG):
            return self._inner.format(record)
        line = copy.copy(record)
        line.exc_info = line.exc_text = line.stack_info = None
        text = self._inner.format(line)
        error = record.exc_info[1]
        if error is None:
            return text
        # The type, and the message too unless the line already says it, as a typed 503's
        # line does: what the traceback's last line would have said, without the frames.
        cause, detail = type(error).__name__, str(error)
        if detail and detail not in text:
            cause = f"{cause}: {detail}"
        return f"{text} ({cause})"


@contextmanager
def command_console() -> Generator[None]:
    """Show what the package logs as one command's console output, for the scope.

    For a command that runs the application in process (`InProcessClient` in
    ``cli/asgi_client.py``, which ``--api``, ``--show``, and ``--check-api`` drive): the
    stderr handler ``server._setup_perf_logging`` attaches is that command's console
    then, not a served server's log, which keeps every traceback. The ``metabrowser``
    logger's handlers are that one and :func:`cli_logging`'s, both stderr; each is shown
    through :class:`_CommandConsoleFormatter` and gets its own formatter back after.
    """

    logger = logging.getLogger("metabrowser")
    kept = [(handler, handler.formatter) for handler in logger.handlers]
    for handler, formatter in kept:
        handler.setFormatter(_CommandConsoleFormatter(formatter, logger))
    try:
        yield
    finally:
        for handler, formatter in kept:
            handler.setFormatter(formatter)
