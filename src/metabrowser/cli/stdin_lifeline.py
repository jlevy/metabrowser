"""Stop serving when stdin reaches EOF (``--exit-on-eof``).

A parent that starts ``metab`` and holds its stdin open, as the macOS app does, gives the
server a lifeline: however the parent ends, the kernel closes the pipe's write end, and
the server reads EOF. A parent that crashes or is force-quit cannot stop its servers;
this way they stop themselves, and nothing has to find them later by pid, a number the
kernel may by then have given to an unrelated process.

The flag is opt-in, since a server started from a shell with stdin at ``/dev/null``
would otherwise stop at once. Whatever arrives on stdin before EOF is read and dropped.

The watch begins as soon as serve mode has its command line (:func:`stop_when_stdin_closes`),
before anything that can block: reading ROOT, dotenv files, the server's and plugins'
imports, KPress's assets, a Git source's acquisition, or the port search. A parent that
ends while startup is held on a slow disk or a network therefore stops the server too.
Only the interpreter's start, the CLI's own imports, and argument parsing come first.
"""

from __future__ import annotations

import os
import select
import threading
from collections.abc import Callable
from typing import Final, NoReturn

from metabrowser.cli.common import exit_after_notices, write_notice_now_or_never
from metabrowser.errors import CLIError
from metabrowser.git.process import stop_process_groups

STDIN_CLOSED_NOTICE: Final[bytes] = b"Stopping Metabrowser: stdin closed.\n"
# A parent going away is an orderly end of serving, not a failure.
STDIN_CLOSED_EXIT_STATUS: Final[int] = 0
# What one read takes from the pipe; the bytes are dropped.
_READ_BYTES: Final[int] = 64 * 1024


def require_open_stdin(*, fd: int = 0) -> None:
    """Refuse to serve with the flag when there is no stdin to watch.

    A closed descriptor would read as an immediate end, so the server would stop as soon
    as it started, which no caller asking for the flag means.
    """
    try:
        os.fstat(fd)
    except OSError as exc:
        raise CLIError(f"--exit-on-eof needs an open stdin to watch: {exc.strerror}") from exc


def _read_until_eof(fd: int) -> None:
    """Read and drop what arrives on ``fd`` until its end.

    A read error counts as the end too: a stdin that can no longer be read, such as a
    terminal that hung up, has lost its parent just as surely. ``EAGAIN`` does not: a
    stdin inherited with ``O_NONBLOCK`` reads it while its writer is alive and has sent
    nothing yet. The wait for it to be readable blocks, so it does not spin, and it
    returns at the end as well as for data. The flag is left as inherited, because it
    belongs to the open file, which other processes may share.
    """

    while True:
        try:
            chunk = os.read(fd, _READ_BYTES)
        except BlockingIOError:
            try:
                if not _wait_until_readable(fd):
                    return
            except OSError:
                return
            continue
        except OSError:
            return
        if not chunk:
            return


def _wait_until_readable(fd: int) -> bool:
    """Block until ``fd`` has data or has ended; whether it is still a descriptor to read.

    With ``poll``, which waits on a descriptor of any number: ``select`` raises
    ``ValueError`` for one past ``FD_SETSIZE``. A descriptor that is not open cannot be
    waited on, which ``poll`` reports and does not raise.
    """

    watcher = select.poll()
    watcher.register(fd, select.POLLIN)
    return not any(flags & select.POLLNVAL for _, flags in watcher.poll())


def watch_for_eof(on_eof: Callable[[], object], *, fd: int = 0) -> threading.Thread:
    """Read ``fd`` on a daemon thread until EOF, then call ``on_eof`` once."""

    def watch() -> None:
        _read_until_eof(fd)
        on_eof()

    thread = threading.Thread(target=watch, name="metabrowser-stdin-lifeline", daemon=True)
    thread.start()
    return thread


def stop_when_stdin_closes(*, fd: int = 0) -> threading.Thread:
    """Refuse a stdin that is not open, then stop the process when it closes."""

    require_open_stdin(fd=fd)
    return watch_for_eof(stop_for_closed_stdin, fd=fd)


def stop_for_closed_stdin() -> NoReturn:
    """Stop the process on the spot, as one Ctrl-C does (see ``serve._stop_now``).

    Runs on the watcher thread while the main thread serves. The notice is a raw write,
    which takes no lock the main thread may hold, and is skipped when stderr cannot take
    it now, so a full stderr nobody reads cannot hold the stop up; stderr's blocking
    mode is put back as the process exits. ``os._exit`` ends every thread at once, so
    neither a request in flight nor a worker thread stuck in a slow read keeps the
    process alive.

    :func:`stop_process_groups` refuses new Git and ``gh`` groups and initiates
    cleanup without relying on the event loop. On macOS, closing their lifelines
    lets the guardians finish even after the server exits.
    """
    write_notice_now_or_never(2, STDIN_CLOSED_NOTICE)
    stop_process_groups()
    exit_after_notices(STDIN_CLOSED_EXIT_STATUS)


__all__ = [
    "STDIN_CLOSED_EXIT_STATUS",
    "STDIN_CLOSED_NOTICE",
    "require_open_stdin",
    "stop_for_closed_stdin",
    "stop_when_stdin_closes",
    "watch_for_eof",
]
