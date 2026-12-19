"""Private Darwin session bootstrap, run directly with ``python -I -S``.

Arguments are LIFE_READ_FD EXEC_STATUS_WRITE_FD CLEANUP_DONE_WRITE_FD followed by
the target and its unchanged arguments. The caller starts a fresh session
and exclusively owns the life writer. Status is R then EOF on exec, or E<errno>\n
on failure. Done is 1 only after killpg(group, 0) reports ESRCH; EOF alone fails.
The caller must reap the leader concurrently with awaiting the guardian's done.

This file deliberately imports no project code: the bootstrap is single-threaded,
then forks its guardian before exec rather than importing the server in a child.
"""

import errno
import os
import select
import signal
import sys
import time

# Setup and teardown bounds. Standalone Mac probes under
# load reached READY in less than a second and group ESRCH in tens of milliseconds;
# these leave scheduler headroom while bounding setup/cleanup failure. Idle guardians
# wait for their owner's EOF for the full duration of the command.
READY_TIMEOUT_S = 5.0
CLEANUP_TIMEOUT_S = 5.0
_POLL_S = 0.005
_PACKET_LIMIT = 32


def _close(fd: int) -> None:
    """Best-effort disposal must not mask the original setup/cleanup failure."""
    try:
        os.close(fd)
    except OSError:
        return


def _write(fd: int, data: bytes) -> bool:
    """Every private message is smaller than PIPE_BUF and has one writer."""
    try:
        return os.write(fd, data) == len(data)
    except OSError:
        return False


def _error(exc: OSError) -> bytes:
    return b"E" + str(exc.errno or errno.EIO).encode("ascii") + b"\n"


def _readable(fds: tuple[int, ...], timeout_s: float) -> list[int]:
    # poll has no FD_SETSIZE ceiling: callers can have thousands of open files.
    watcher = select.poll()
    for fd in fds:
        watcher.register(fd, select.POLLIN | select.POLLHUP | select.POLLERR)
    events = watcher.poll(max(0, int(timeout_s * 1000 + 0.999)))
    if any(flags & select.POLLNVAL for _, flags in events):
        raise OSError(errno.EBADF, "invalid bootstrap descriptor")
    return [fd for fd, _ in events]


def _stopped(life: int) -> bool:
    # The parent writes no data. Treat an unexpected byte as a stop too, never as
    # permission to launch work after the life channel became readable.
    return bool(_readable((life,), 0.0))


def _close_for_guardian(keep: set[int]) -> None:
    null = os.open("/dev/null", os.O_RDWR)
    try:
        for fd in (0, 1, 2):
            os.dup2(null, fd)
    finally:
        if null > 2:
            _close(null)
    os.chdir("/")  # A guardian must not keep the repository or mount busy.
    # Darwin's descriptor directory avoids walking a possibly enormous open-file
    # limit. listdir closes its own directory descriptor before this loop runs.
    for name in os.listdir("/dev/fd"):
        fd = int(name)
        if fd > 2 and fd not in keep:
            _close(fd)


def _kill_group(group: int) -> None:
    try:
        os.killpg(group, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        return


def _cleanup(group: int, done: int) -> None:
    deadline = time.monotonic() + CLEANUP_TIMEOUT_S
    while True:
        try:
            os.killpg(group, 0)
        except ProcessLookupError:
            _write(done, b"1")
            return
        except PermissionError:
            # A zombie-only Darwin group reports EPERM. It still exists: the
            # parent/reaper must reap it before the strict ESRCH acknowledgement.
            pass
        if time.monotonic() >= deadline:
            return
        _kill_group(group)
        time.sleep(min(_POLL_S, max(0.0, deadline - time.monotonic())))


def _guardian(life: int, ready: int, done: int, group: int) -> None:
    # EPIPE from a dead observer must not abort the owner-independent cleanup.
    signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGCHLD):
        signal.signal(sig, signal.SIG_DFL)
    os.setpgid(0, 0)
    # This membership reserves L's identifier after its process is reaped:
    # Darwin's PID allocator excludes existing session and process-group IDs.
    if os.getsid(0) != group or os.getpgrp() != os.getpid():
        raise OSError(errno.EPERM, "guardian lost the private session")
    if _stopped(life) or not _write(ready, b"R"):
        _close(ready)
        _close(life)
        _cleanup(group, done)
        return
    _close(ready)
    os.read(life, 1)  # EOF, or unexpected data, ends this job's ownership.
    _close(life)
    _cleanup(group, done)


def _middle(life: int, ready: int, done: int, group: int) -> None:
    try:
        # Close target locks, exec status, and tool stdio before even forking G.
        _close_for_guardian({life, ready, done})
        if os.fork() != 0:
            os._exit(0)
        _guardian(life, ready, done, group)
    except OSError as exc:
        _write(ready, _error(exc))
    finally:
        for fd in (life, ready, done):
            _close(fd)
    os._exit(0)


def _reap_middle(pid: int, life: int, deadline: float) -> int:
    while True:
        if _stopped(life):
            raise OSError(errno.ECANCELED, "owner closed during setup")
        waited, status = os.waitpid(pid, os.WNOHANG)
        if waited == pid:
            return status
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise OSError(errno.ETIMEDOUT, "intermediate did not exit")
        _readable((life,), min(_POLL_S, remaining))


def _ready(life: int, ready: int, deadline: float) -> None:
    packet = b""
    while True:
        if _stopped(life):
            raise OSError(errno.ECANCELED, "owner closed before READY")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise OSError(errno.ETIMEDOUT, "guardian did not become ready")
        readable = _readable((life, ready), remaining)
        if life in readable:
            raise OSError(errno.ECANCELED, "owner closed before READY")
        if ready not in readable:
            continue
        data = os.read(ready, _PACKET_LIMIT)
        if not data:
            raise OSError(errno.EIO, "guardian closed before READY")
        packet += data
        if packet == b"R":
            return
        if packet.startswith(b"E") and packet.endswith(b"\n"):
            try:
                number = int(packet[1:-1])
            except ValueError:
                number = errno.EIO
            raise OSError(number, "guardian setup failed")
        if len(packet) >= _PACKET_LIMIT or not packet.startswith(b"E"):
            raise OSError(errno.EPROTO, "invalid guardian READY")


def _bootstrap(life: int, status: int, done: int, target: list[str]) -> None:
    middle: int | None = None
    ready = -1
    ignored_chld = signal.getsignal(signal.SIGCHLD) == signal.SIG_IGN
    try:
        if sys.platform != "darwin":
            raise OSError(errno.ENOSYS, "Darwin bootstrap used on another platform")
        if len({life, status, done}) != 3 or min(life, status, done) < 3:
            raise OSError(errno.EINVAL, "protocol descriptors must be distinct and above stdio")
        for fd in (life, status, done):
            os.fstat(fd)
        group = os.getpid()
        if os.getsid(0) != group or os.getpgrp() != group:
            raise OSError(errno.EPERM, "bootstrap must lead a fresh session")
        if not target:
            raise OSError(errno.EINVAL, "missing target executable")
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)
        deadline = time.monotonic() + READY_TIMEOUT_S
        ready, ready_write = os.pipe()
        middle = os.fork()
        if middle == 0:
            _close(ready)
            _middle(life, ready_write, done, group)
        _close(ready_write)
        _ready(life, ready, deadline)
        middle_status = _reap_middle(middle, life, deadline)
        middle = None
        if middle_status != 0:
            raise OSError(errno.EIO, "intermediate setup failed")
        try:
            os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            pass
        else:
            raise OSError(errno.ECHILD, "unexpected bootstrap child")
        os.set_inheritable(status, False)
        if _stopped(life):
            raise OSError(errno.ECANCELED, "owner closed before exec")
        if not _write(status, b"R"):
            raise OSError(errno.EPIPE, "exec status reader closed")
        # Match subprocess.Popen(restore_signals=True), including an inherited
        # ignored CHLD disposition temporarily reset for the intermediate wait.
        signal.signal(signal.SIGCHLD, signal.SIG_IGN if ignored_chld else signal.SIG_DFL)
        for name in ("SIGPIPE", "SIGXFZ", "SIGXFSZ"):
            sig = getattr(signal, name, None)
            if sig is not None:
                signal.signal(sig, signal.SIG_DFL)
        if _stopped(life):
            raise OSError(errno.ECANCELED, "owner closed immediately before exec")
        _close(life)
        _close(done)
        _close(ready)
        os.execvp(target[0], target)
    except OSError as exc:
        # A failed exec happens after restoring default SIGPIPE. Ignore it again
        # so reporting EPIPE to an already dead parent cannot prevent exit 125.
        signal.signal(signal.SIGPIPE, signal.SIG_IGN)
        _write(status, _error(exc))
        if middle is not None:
            # This is our unreaped direct child in this single-threaded process;
            # no other waiter can free/reassign its PID between check and signal.
            try:
                os.kill(middle, signal.SIGKILL)
                os.waitpid(middle, os.WNOHANG)
            except OSError:
                pass  # Preserve the original setup error while disposing our child.
    finally:
        for fd in (life, status, done, ready):
            _close(fd)
    os._exit(125)


def main() -> None:
    # A bad/missing descriptor number cannot be reported through an unknown FD.
    try:
        life, status, done = map(int, sys.argv[1:4])
    except ValueError:
        os._exit(125)
    _bootstrap(life, status, done, sys.argv[4:])


if __name__ == "__main__":
    main()
