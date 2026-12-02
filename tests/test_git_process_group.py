"""A timed-out or cancelled acquisition Git kills its helpers, not only itself (mb-lp89).

Fetch and clone fork helpers (``upload-pack``, ``index-pack``, ``remote-https``). Killing
only the ``git`` process orphans them, still holding the staging directory and the
network. A shell alias stands in for a helper: ``git`` forks ``sh``, which forks
``sleep`` and records its pid.

A stop that exits without unwinding (Ctrl-C, a hangup, a closed stdin under
``--exit-on-eof``) kills the groups first, including one whose spawn is still under way.
"""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

import metabrowser.git.process as process_module
from metabrowser.cli import stdin_lifeline
from metabrowser.cli.serve import _stop_now
from metabrowser.git.process import (
    ACQUISITION_POLICY,
    READ_POLICY,
    GitError,
    GitTimeoutError,
    GitUnavailableError,
    kill_live_process_groups,
    run_git,
    spawn_git_process,
)
from tests.child_io import read_line
from tests.loop_gate import held_until
from tests.required_tools import needs_git, require_git

pytestmark = [
    pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX-only"),
    needs_git,
]


def _alias_args(pid_file: Path) -> list[str]:
    script = f"!sleep 60 & echo $! > '{pid_file}'; wait"
    return ["-c", f"alias.hang={script}", "hang"]


def _wait_for_pid(pid_file: Path) -> int:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        text = pid_file.read_text() if pid_file.exists() else ""
        if text.strip():
            return int(text)
        time.sleep(0.02)
    raise AssertionError("the helper never started")


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _gone_within(pid: int, seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not _alive(pid):
            return True
        time.sleep(0.02)
    return False


def _kill_leftover(pid: int) -> None:
    if _alive(pid):
        os.kill(pid, 9)


def test_acquisition_timeout_kills_the_helper_git_forked(tmp_path: Path) -> None:
    pid_file = tmp_path / "helper.pid"
    with pytest.raises(GitTimeoutError):
        asyncio.run(
            run_git(_alias_args(pid_file), cwd=tmp_path, policy=ACQUISITION_POLICY, timeout_s=1)
        )
    helper = _wait_for_pid(pid_file)
    try:
        assert _gone_within(helper), "the forked helper outlived the timed-out git"
    finally:
        _kill_leftover(helper)


def test_acquisition_cancellation_kills_the_helper_git_forked(tmp_path: Path) -> None:
    pid_file = tmp_path / "helper.pid"

    async def cancel_while_running() -> None:
        task = asyncio.ensure_future(
            run_git(_alias_args(pid_file), cwd=tmp_path, policy=ACQUISITION_POLICY)
        )
        await asyncio.to_thread(_wait_for_pid, pid_file)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(asyncio.wait_for(cancel_while_running(), timeout=30))
    helper = _wait_for_pid(pid_file)
    try:
        assert _gone_within(helper), "the forked helper outlived the cancelled git"
    finally:
        _kill_leftover(helper)


def test_a_cancellation_while_git_is_starting_kills_its_helpers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cancellation lands after the child exists but before the spawn returns it.

    asyncio's own cleanup for an interrupted ``create_subprocess_exec`` kills only the
    ``git`` process, which leaves the helpers it already forked running. The spawn is
    held open here, after the real process started, until the cancellation has been
    sent, which is the window a terminal hangup hit about one run in four. Held on an
    event, not for a fixed time: a pause can end before the cancellation is sent, and
    the test then passes on the ordinary path.
    """

    pid_file = tmp_path / "helper.pid"
    real_spawn = asyncio.create_subprocess_exec
    spawned = asyncio.Event()
    cancellation_sent = asyncio.Event()

    async def slow_spawn(*args: Any, **kwargs: Any) -> asyncio.subprocess.Process:
        proc = await real_spawn(*args, **kwargs)
        spawned.set()
        await asyncio.to_thread(_wait_for_pid, pid_file)
        await cancellation_sent.wait()
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", slow_spawn)

    async def cancel_while_spawning() -> None:
        task = asyncio.ensure_future(
            run_git(_alias_args(pid_file), cwd=tmp_path, policy=ACQUISITION_POLICY)
        )
        await spawned.wait()
        await asyncio.to_thread(_wait_for_pid, pid_file)
        task.cancel()
        cancellation_sent.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(asyncio.wait_for(cancel_while_spawning(), timeout=30))
    helper = _wait_for_pid(pid_file)
    try:
        assert _gone_within(helper), "a helper outlived a cancellation during spawn"
    finally:
        _kill_leftover(helper)


def test_read_policy_keeps_git_in_the_callers_process_group(tmp_path: Path) -> None:
    """Request-path reads stay in the foreground group so terminal Ctrl-C still reaches them."""

    assert not READ_POLICY.own_process_group
    assert ACQUISITION_POLICY.own_process_group
    pid_file = tmp_path / "helper.pid"
    script = f"!echo $(ps -o pgid= -p $$) > '{pid_file}'"
    asyncio.run(run_git(["-c", f"alias.pg={script}", "pg"], cwd=tmp_path, policy=READ_POLICY))
    assert int(pid_file.read_text()) == os.getpgid(0)


def test_an_unexpected_failure_while_waiting_kills_the_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not only a timeout or a cancellation: any exception out of the wait reaps the group."""

    import metabrowser.git.process as process_module

    pid_file = tmp_path / "helper.pid"
    real_read = process_module._read_capped

    async def failing_read(stream: Any, limit: int) -> tuple[bytes, bool]:
        await asyncio.to_thread(_wait_for_pid, pid_file)
        raise RuntimeError("the reader broke")

    registered: list[asyncio.subprocess.Process] = []
    real_register = process_module._register_group

    def recording_register(proc: asyncio.subprocess.Process) -> None:
        registered.append(proc)
        real_register(proc)

    monkeypatch.setattr(process_module, "_register_group", recording_register)
    monkeypatch.setattr(process_module, "_read_capped", failing_read)
    with pytest.raises(RuntimeError, match="the reader broke"):
        asyncio.run(
            asyncio.wait_for(
                run_git(_alias_args(pid_file), cwd=tmp_path, policy=ACQUISITION_POLICY), 30
            )
        )
    monkeypatch.setattr(process_module, "_read_capped", real_read)
    helper = _wait_for_pid(pid_file)
    try:
        assert _gone_within(helper), "the forked helper outlived the failed wait"
    finally:
        _kill_leftover(helper)
    # Reaped, so the exit path no longer knows it.
    assert [proc.pid in process_module._LIVE_PROCESS_GROUPS for proc in registered] == [False]


def test_the_exit_path_kills_live_groups_and_skips_reaped_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``kill_live_process_groups`` signals only children not yet reaped.

    A reaped child's group ID may already belong to an unrelated process.
    """

    import metabrowser.git.process as process_module

    pid_file = tmp_path / "helper.pid"

    async def scenario() -> list[int]:
        finished = await spawn_git_process(["--version"], cwd=tmp_path, policy=ACQUISITION_POLICY)
        await finished.wait()
        hanging = await spawn_git_process(
            _alias_args(pid_file), cwd=tmp_path, policy=ACQUISITION_POLICY
        )
        await asyncio.to_thread(_wait_for_pid, pid_file)
        signalled: list[int] = []
        real_killpg = os.killpg

        def recording_killpg(pgid: int, signum: int) -> None:
            signalled.append(pgid)
            real_killpg(pgid, signum)

        monkeypatch.setattr(process_module.os, "killpg", recording_killpg)
        kill_live_process_groups()
        monkeypatch.setattr(process_module.os, "killpg", real_killpg)
        await process_module.complete_process_group(hanging)
        await process_module.complete_process_group(finished)
        await hanging.wait()
        assert finished.pid not in signalled
        return signalled

    signalled = asyncio.run(asyncio.wait_for(scenario(), timeout=30))
    helper = _wait_for_pid(pid_file)
    try:
        assert _gone_within(helper), "the forked helper outlived the exit path"
    finally:
        _kill_leftover(helper)
    assert len(signalled) == (0 if sys.platform == "darwin" else 1)


# ── A stop while a group is starting ──────────────────────────────────────

# A stop's own bound on waiting is a couple of seconds; this bounds only a process that
# does not stop at all, so the test fails instead of hanging the suite.
_STOP_TIMEOUT_S = 15.0


@pytest.fixture
def fresh_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    """A stop is for good and process-wide, so each test that stops gets its own."""

    monkeypatch.setattr(process_module, "_GROUP_STOP", process_module._GroupStop())


class _HeldSpawn:
    """A spawn held after the child exists and before it returns, until ``release``.

    That is the window a stop used to miss: the group's ID is known only once the spawn
    returns, a few event-loop turns after the fork, and the registry learns it then.
    Held on events, not for a time, so the stop always lands inside the window.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, reap_first: bool = False) -> None:
        self.started = threading.Event()
        self.reaped = threading.Event()
        self.release = threading.Event()
        self.procs: list[asyncio.subprocess.Process] = []
        real_spawn = asyncio.create_subprocess_exec

        async def held_spawn(*args: Any, **kwargs: Any) -> asyncio.subprocess.Process:
            proc = await real_spawn(*args, **kwargs)
            self.procs.append(proc)
            self.started.set()
            if reap_first:
                # The child ends and is reaped before the spawn returns to its caller.
                await proc.wait()
                self.reaped.set()
            await held_until(self.release, 30)
            return proc

        monkeypatch.setattr(asyncio, "create_subprocess_exec", held_spawn)


def _held_lock(path: Path) -> int:
    """A descriptor holding an exclusive ``flock`` on *path*, as a fetch lock is held."""

    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def _lock_free_within(path: Path, seconds: float = 5.0) -> bool:
    fd = os.open(path, os.O_RDWR)
    try:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                time.sleep(0.02)
                continue
            fcntl.flock(fd, fcntl.LOCK_UN)
            return True
        return False
    finally:
        os.close(fd)


def _release_once_the_stop_kills(held: _HeldSpawn, monkeypatch: pytest.MonkeyPatch) -> None:
    """Let the held spawn go only once the stop has begun: its first kill of the groups."""

    real_kill = process_module._kill_owned_groups

    def kill_then_release(stop: process_module._GroupStop) -> None:
        real_kill(stop)
        held.release.set()

    monkeypatch.setattr(process_module, "_kill_owned_groups", kill_then_release)


async def _end(task: asyncio.Future[bytes]) -> None:
    """End a ``run_git`` task, killed by the stop or cancelled here, without waiting long."""

    task.cancel()
    with contextlib.suppress(asyncio.CancelledError, GitError, TimeoutError):
        await asyncio.wait_for(task, 20)


@pytest.mark.usefixtures("fresh_stop")
def test_a_closed_stdin_kills_a_group_still_starting_and_frees_its_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stop begins after the child exists and before its group is registered.

    The group must still be killed, with the helper it forked and the fetch lock it
    inherited (cache locks are ``flock`` on a descriptor the child holds), and the stop
    exits once the spawn has ended. Before, the stop killed what the registry held at
    that moment, which did not include this group, and exited, leaving the helper
    running and the lock held.
    """

    pid_file = tmp_path / "helper.pid"
    lock_path = tmp_path / "fetch.lock"
    lock_fd = _held_lock(lock_path)
    held = _HeldSpawn(monkeypatch)
    exits: list[int] = []
    monkeypatch.setattr(os, "_exit", exits.append)

    _release_once_the_stop_kills(held, monkeypatch)

    async def scenario() -> tuple[int, bool, bool]:
        task = asyncio.ensure_future(
            run_git(
                _alias_args(pid_file),
                cwd=tmp_path,
                policy=ACQUISITION_POLICY,
                pass_fds=(lock_fd,),
            )
        )
        await held_until(held.started, 30)
        os.close(lock_fd)  # From here only Git and its helpers hold the lock.
        helper = await asyncio.to_thread(_wait_for_pid, pid_file)
        stopper = threading.Thread(target=stdin_lifeline.stop_for_closed_stdin, daemon=True)
        stopper.start()
        await asyncio.to_thread(stopper.join, 20)
        gone = await asyncio.to_thread(_gone_within, helper)
        lock_free = await asyncio.to_thread(_lock_free_within, lock_path)
        await _end(task)
        return helper, gone, lock_free

    helper, gone, lock_free = asyncio.run(asyncio.wait_for(scenario(), timeout=50))
    try:
        assert gone, "the helper of a group still starting outlived the stop"
        assert lock_free, "the fetch lock outlived the stop"
        assert exits[:1] == [0]
    finally:
        _kill_leftover(helper)


@pytest.mark.usefixtures("fresh_stop")
def test_an_interrupt_while_a_group_is_starting_kills_it_and_exits_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ctrl-C lands on the event loop's own thread, between the fork and the registry.

    The handler cannot wait for the spawn on the thread that has to finish it, and need
    not: the kernel lists the child, so the handler kills its group and exits with the
    interrupt's status there and then. Before the stop counted spawns, the handler
    exited and the group was never killed.
    """

    pid_file = tmp_path / "helper.pid"
    held = _HeldSpawn(monkeypatch)
    exits: list[int] = []
    monkeypatch.setattr(os, "_exit", exits.append)
    previous = signal.signal(signal.SIGINT, _stop_now)

    async def scenario() -> tuple[int, list[int], bool]:
        task = asyncio.ensure_future(
            run_git(_alias_args(pid_file), cwd=tmp_path, policy=ACQUISITION_POLICY)
        )
        await held_until(held.started, 30)
        helper = await asyncio.to_thread(_wait_for_pid, pid_file)
        # The handler runs here, on this thread, while the spawn is held.
        signal.raise_signal(signal.SIGINT)
        during = list(exits)
        held.release.set()
        with contextlib.suppress(GitError, TimeoutError):
            await asyncio.wait_for(asyncio.shield(task), 20)
        gone = await asyncio.to_thread(_gone_within, helper)
        await _end(task)
        return helper, during, gone

    try:
        helper, during, gone = asyncio.run(asyncio.wait_for(scenario(), timeout=50))
    finally:
        signal.signal(signal.SIGINT, previous)
    try:
        assert during == [130], "one interrupt did not stop the process"
        assert gone, "the helper of a group still starting outlived the interrupt"
        assert exits[:1] == [130]
    finally:
        _kill_leftover(helper)


@pytest.mark.usefixtures("fresh_stop")
def test_no_group_is_started_once_a_stop_has_begun(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exits: list[int] = []
    monkeypatch.setattr(os, "_exit", exits.append)
    stdin_lifeline.stop_for_closed_stdin()
    assert exits[:1] == [0]
    started: list[asyncio.subprocess.Process] = []
    real_spawn = asyncio.create_subprocess_exec

    async def recording_spawn(*args: Any, **kwargs: Any) -> asyncio.subprocess.Process:
        proc = await real_spawn(*args, **kwargs)
        started.append(proc)
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", recording_spawn)
    with pytest.raises(GitUnavailableError, match="stopping"):
        asyncio.run(spawn_git_process(["--version"], cwd=tmp_path, policy=ACQUISITION_POLICY))
    assert started == []


@pytest.mark.usefixtures("fresh_stop")
def test_a_group_reaped_before_its_spawn_returns_is_never_signalled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A child that exits and is reaped while its spawn is held has given up its ID.

    The kernel may hand that ID to an unrelated process group at once, so the stop that
    was waiting for the spawn must finish without ever passing it to ``killpg``.
    """

    held = _HeldSpawn(monkeypatch, reap_first=True)
    exits: list[int] = []
    monkeypatch.setattr(os, "_exit", exits.append)
    signalled: list[int] = []
    real_killpg = os.killpg

    def recording_killpg(pgid: int, signum: int) -> None:
        signalled.append(pgid)
        real_killpg(pgid, signum)

    monkeypatch.setattr(os, "killpg", recording_killpg)
    _release_once_the_stop_kills(held, monkeypatch)

    async def scenario() -> int:
        task = asyncio.ensure_future(
            spawn_git_process(["--version"], cwd=tmp_path, policy=ACQUISITION_POLICY)
        )
        await held_until(held.started, 30)
        await held_until(held.reaped, 30)
        stopper = threading.Thread(target=stdin_lifeline.stop_for_closed_stdin, daemon=True)
        stopper.start()
        await held_until(held.release, 30)
        proc = await asyncio.wait_for(task, 20)
        await asyncio.to_thread(stopper.join, 20)
        assert not stopper.is_alive(), "the stop never finished"
        return proc.pid

    pid = asyncio.run(asyncio.wait_for(scenario(), timeout=50))
    assert pid not in signalled
    assert exits[:1] == [0]


# A process that runs a real acquisition Git, with a helper and a fetch lock it inherits,
# whose spawn is held after the fork for good: its event loop's thread stuck, its
# set-up failing once a stop has begun, or the loop running and the spawn never returning.
# It stops by its own --exit-on-eof and Ctrl-C paths, with a real os._exit.
_HELD_SPAWN_DRIVER = """
import asyncio, fcntl, os, sys, time

import metabrowser.git.process as process
from metabrowser.cli.serve import stop_on_interrupt
from metabrowser.cli.stdin_lifeline import stop_when_stdin_closes

mode, workdir, lock_path, pid_file = sys.argv[1:5]
lock_fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
fcntl.flock(lock_fd, fcntl.LOCK_EX)
real_spawn = asyncio.create_subprocess_exec


async def held_spawn(*args, **kwargs):
    proc = await real_spawn(*args, **kwargs)
    os.close(lock_fd)  # From here only Git and its helper hold the lock.
    print("spawned", flush=True)
    if mode == "stalled":
        time.sleep(600)  # The loop's thread is stuck: nothing on it runs again.
    elif mode == "failed":
        while not process._GROUP_STOP.requested:
            await asyncio.sleep(0.01)
        raise OSError("the pipes would not connect")
    else:
        await asyncio.Event().wait()  # The loop runs; this spawn never returns.
    return proc


asyncio.create_subprocess_exec = held_spawn
stop_on_interrupt()
stop_when_stdin_closes()
script = f"!sleep 60 & echo $! > '{pid_file}'; wait"
try:
    asyncio.run(
        process.run_git(
            ["-c", f"alias.hang={script}", "hang"],
            cwd=workdir,
            policy=process.ACQUISITION_POLICY,
            pass_fds=(lock_fd,),
        )
    )
except process.GitError:
    pass  # A server goes on serving after a failed fetch; only a stop ends it.
while True:
    time.sleep(1)
"""


@pytest.mark.parametrize(
    ("mode", "stop", "status"),
    [
        ("stalled", "stdin closes", 0),
        ("failed", "stdin closes", 0),
        ("held", "interrupt", 130),
        ("stalled", "interrupt", 130),
    ],
    ids=["eof-loop-stuck", "eof-set-up-fails", "sigint-spawn-held", "sigint-loop-stuck"],
)
def test_a_stop_kills_a_group_whose_spawn_never_registers(
    mode: str, stop: str, status: int, tmp_path: Path
) -> None:
    """The group is the stop's from its fork on, whether or not its spawn ever returns.

    The registry learns a group only when its spawn returns, which needs the event
    loop. Here the spawn is held after the fork past any wait: the loop's thread stuck,
    its set-up failing once the stop has begun, or the loop running and the spawn never
    returning. Each stop must still kill the group, with the helper it forked and the
    fetch lock it inherited, and exit with its own status, in a bounded time. Before,
    the stop for a closed stdin exited after its wait and left them running, or exited
    from the failed set-up without killing them; one Ctrl-C did not exit at all.
    """

    lock_path = tmp_path / "fetch.lock"
    pid_file = tmp_path / "helper.pid"
    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            _HELD_SPAWN_DRIVER,
            mode,
            str(tmp_path),
            str(lock_path),
            str(pid_file),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    helper: int | None = None
    try:
        assert read_line(process).strip() == "spawned"
        helper = _wait_for_pid(pid_file)
        assert process.stdin is not None
        if stop == "interrupt":
            process.send_signal(signal.SIGINT)
        else:
            process.stdin.close()
            process.stdin = None
        try:
            returncode = process.wait(timeout=_STOP_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            pytest.fail(f"{stop}: the process did not stop with its spawn held ({mode})")
        gone = _gone_within(helper)
        lock_free = _lock_free_within(lock_path)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        if helper is not None:
            _kill_leftover(helper)
    assert returncode == status, process.stderr.read() if process.stderr else ""
    assert gone, "the helper of a group whose spawn never registered outlived the stop"
    assert lock_free, "the fetch lock outlived the stop"


# ── What a stop may signal ────────────────────────────────────────────────


def _group_gone_within(pgid: int, seconds: float = 5.0) -> bool:
    """Whether nothing of group *pgid* runs any more (a zombie member answers EPERM)."""

    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            os.killpg(pgid, 0)
        except (ProcessLookupError, PermissionError):
            return True
        time.sleep(0.02)
    return False


@pytest.mark.skipif(sys.platform == "darwin", reason="Darwin admits the guardian before fork")
@pytest.mark.usefixtures("fresh_stop")
def test_a_spawn_that_registers_during_the_first_look_is_still_killed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A spawn on another thread forks and registers between the stop's first look and
    its check for spawns under way, so the check finds none and nothing waits.

    The stop must still look once more before its caller exits. Before, it looked again
    only when it had waited, and the Git, its helper and its fetch lock outlived it.
    """

    pid_file = tmp_path / "helper.pid"
    lock_path = tmp_path / "fetch.lock"
    lock_fd = _held_lock(lock_path)
    fork = threading.Event()
    ended = threading.Event()
    real_spawn = asyncio.create_subprocess_exec

    async def admitted_then_forked(*args: Any, **kwargs: Any) -> asyncio.subprocess.Process:
        # Counted as under way from here, and forked only once the stop has looked.
        await held_until(fork, 30)
        return await real_spawn(*args, **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", admitted_then_forked)
    real_end = process_module._end_group_spawn

    def ending(*args: Any) -> None:
        real_end(*args)
        ended.set()

    monkeypatch.setattr(process_module, "_end_group_spawn", ending)
    real_look = process_module._kill_owned_groups
    looks: list[int] = []

    def look(stop: process_module._GroupStop) -> None:
        real_look(stop)
        looks.append(1)
        if len(looks) == 1:
            fork.set()
            assert ended.wait(30), "the spawn never registered"

    monkeypatch.setattr(process_module, "_kill_owned_groups", look)

    def serve() -> None:
        async def fetch() -> None:
            with contextlib.suppress(GitError):
                await run_git(
                    _alias_args(pid_file),
                    cwd=tmp_path,
                    policy=ACQUISITION_POLICY,
                    pass_fds=(lock_fd,),
                )

        with contextlib.suppress(TimeoutError):
            asyncio.run(asyncio.wait_for(fetch(), 40))

    loop = threading.Thread(target=serve, daemon=True)
    loop.start()
    deadline = time.monotonic() + 30
    while not process_module._GROUP_STOP.in_flight:
        assert time.monotonic() < deadline, "the spawn was never admitted"
        time.sleep(0.01)
    try:
        process_module.stop_process_groups()
        os.close(lock_fd)  # Forked by now: from here only Git and its helper hold it.
        lock_free = _lock_free_within(lock_path)
    finally:
        process_module.kill_live_process_groups()
        loop.join(30)
    helper = int(pid_file.read_text()) if pid_file.exists() and pid_file.read_text() else None
    if helper is not None:
        assert _gone_within(helper), "the helper outlived the stop"
    assert lock_free, "the fetch lock outlived the stop"


@pytest.mark.skipif(
    sys.platform == "darwin", reason="Darwin uses a lifeline instead of a PID snapshot"
)
@pytest.mark.parametrize("entry", ["registered", "registered-reaped", "unregistered"])
@pytest.mark.usefixtures("fresh_stop")
def test_a_child_reaped_after_the_listing_is_never_signalled(
    entry: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another thread reaps a listed child before the stop signals it.

    Its ID is then free, and a new process may lead a group by that ID; here one does,
    running the same program. The stop must not signal it, whether the registry still
    holds the child (``returncode`` not yet set, or set) or only the kernel listed it.
    """

    # A child that sleeps, as this interpreter; no tool to look up.
    program = sys.executable
    child = subprocess.Popen([program, "-c", "import time; time.sleep(60)"], start_new_session=True)
    pid = child.pid
    stop = process_module._GROUP_STOP
    # The program, as a stop knew it before and as it knows it now.
    stop.programs.update({Path(program).name, os.path.realpath(program)})
    if entry != "unregistered":
        stand_in = SimpleNamespace(pid=pid, returncode=-9 if entry == "registered-reaped" else None)
        monkeypatch.setitem(
            process_module._LIVE_PROCESS_GROUPS, pid, cast("asyncio.subprocess.Process", stand_in)
        )
    process_module.prepare_child_listing()
    real_list = process_module.child_pids

    def listed_then_reaped() -> list[int] | None:
        listed = real_list()
        if child.returncode is None:
            assert listed is not None and pid in listed
            child.kill()
            child.wait()  # Reaped: the ID is free from here.
        return listed

    real_getpgid = os.getpgid
    real_executable = process_module.executable
    monkeypatch.setattr(process_module, "child_pids", listed_then_reaped)
    # The replacement: a new group by the same ID, running the same program.
    monkeypatch.setattr(os, "getpgid", lambda p: p if p == pid else real_getpgid(p))
    monkeypatch.setattr(
        process_module,
        "executable",
        lambda p: os.path.realpath(program) if p == pid else real_executable(p),
    )
    signalled: list[int] = []
    monkeypatch.setattr(os, "killpg", lambda pgid, signum: signalled.append(pgid))
    try:
        process_module._kill_owned_groups(stop)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
    assert pid not in signalled


def _git_on_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, launch: str, target: Path
) -> None:
    """Put a ``git`` whose launch path is *launch* (``bin/git``) first on ``PATH``."""

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "git").symlink_to(target)
    monkeypatch.setenv("PATH", f"{launch}{os.pathsep}{os.environ['PATH']}")
    process_module.git_executable.cache_clear()


def _copy_of_git(tmp_path: Path, name: str) -> Path:
    real = os.path.realpath(require_git())
    copy = tmp_path / "real" / name
    copy.parent.mkdir(exist_ok=True)
    shutil.copyfile(real, copy)
    copy.chmod(0o755)
    return copy


def _held_git_is_killed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> bool:
    """Start an acquisition Git whose spawn never returns, stop, and say if it was killed."""

    held = _HeldSpawn(monkeypatch)
    pid_file = tmp_path / "helper.pid"

    async def scenario() -> bool:
        task = asyncio.ensure_future(
            run_git(_alias_args(pid_file), cwd=tmp_path, policy=ACQUISITION_POLICY)
        )
        await held_until(held.started, 30)
        await asyncio.to_thread(_wait_for_pid, pid_file)
        process_module.stop_process_groups()
        killed = await asyncio.to_thread(_group_gone_within, held.procs[0].pid)
        if not killed:
            os.killpg(held.procs[0].pid, signal.SIGKILL)
        held.release.set()
        await _end(task)
        return killed

    return asyncio.run(asyncio.wait_for(scenario(), timeout=50))


@pytest.fixture
def fresh_git_lookup() -> Generator[None]:
    """``git_executable`` is cached for the process: look it up again around the test."""

    process_module.git_executable.cache_clear()
    yield
    process_module.git_executable.cache_clear()


@pytest.mark.usefixtures("fresh_stop", "fresh_git_lookup")
def test_a_stop_knows_git_by_the_file_it_runs_under_another_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``git`` on ``PATH`` is a link to a binary of another name, as a versioned install is.

    The kernel names the binary, not the link, so the stop matches the file the spawn
    resolved to. Before, it compared names, ``git`` with ``git2.50``, and left the group.
    """

    target = _copy_of_git(tmp_path, "git2.50")
    _git_on_path(tmp_path, monkeypatch, str(tmp_path / "bin"), target)
    assert _held_git_is_killed(tmp_path, monkeypatch)


@pytest.mark.usefixtures("fresh_stop", "fresh_git_lookup")
def test_a_stop_knows_git_launched_by_a_relative_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A relative ``PATH`` entry gives a relative launch path, resolved in Git's cwd."""

    real = Path(os.path.realpath(require_git()))
    monkeypatch.chdir(tmp_path)
    _git_on_path(tmp_path, monkeypatch, "bin", real)
    assert process_module.git_executable() == os.path.join("bin", "git")
    assert _held_git_is_killed(tmp_path, monkeypatch)


@pytest.mark.usefixtures("fresh_stop")
def test_a_stop_leaves_an_unrelated_program_of_the_same_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A child named ``git`` that is another file is not one of the stop's groups.

    Here it is a copy of Git at another path, started in a session of its own as the
    standard library starts a browser. Before, any ``git`` matched by name and was killed.
    """

    other = _copy_of_git(tmp_path, "git")
    unrelated = subprocess.Popen(
        [str(other), "cat-file", "--batch"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        assert _held_git_is_killed(tmp_path, monkeypatch)
        assert unrelated.poll() is None, "the stop killed a program that only shares a name"
    finally:
        unrelated.kill()
        unrelated.wait()


@pytest.mark.usefixtures("fresh_stop")
def _gh_link(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Put first on ``PATH`` a ``gh`` that links to a script of another name; return it."""

    target = tmp_path / "real" / "gh2.50"
    target.parent.mkdir()
    target.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    target.chmod(0o755)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").symlink_to(target)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return target


@pytest.mark.usefixtures("fresh_stop")
def test_gh_is_known_by_the_file_it_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """gh's spawn records the file its launch path resolves to, as Git's does."""

    from metabrowser.builtin_plugins.github import gh as gh_module

    target = _gh_link(tmp_path, monkeypatch)
    asyncio.run(gh_module._run(["--version"], timeout_s=20, max_bytes=1 << 16))
    if sys.platform != "darwin":
        assert os.path.realpath(target) in process_module._GROUP_STOP.programs


@pytest.mark.usefixtures("fresh_stop")
def test_an_absolute_launch_needs_no_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The server's current directory may be removed under it.

    A launch by an absolute path still runs, inheriting that directory, as
    ``subprocess`` allows; so its identity must not need the directory either. gh's
    ordinary spawn passes no cwd. Before, the lookup asked for the current directory
    first and the spawn failed with it.
    """

    from metabrowser.builtin_plugins.github import gh as gh_module

    target = _gh_link(tmp_path, monkeypatch)
    gone = tmp_path / "gone"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()
    with pytest.raises(FileNotFoundError):
        os.getcwd()
    completed = asyncio.run(gh_module._run(["--version"], timeout_s=20, max_bytes=1 << 16))
    assert completed.returncode == 0
    if sys.platform != "darwin":
        assert os.path.realpath(target) in process_module._GROUP_STOP.programs


def _apple_git() -> str | None:
    """Apple's ``/usr/bin/git``, when it is a shim that hands over to a developer tool."""

    if sys.platform != "darwin" or not os.path.exists("/usr/bin/git"):
        return None
    found = subprocess.run(
        ["/usr/bin/xcrun", "--find", "git"], capture_output=True, text=True, check=False
    )
    return found.stdout.strip() if found.returncode == 0 and found.stdout.strip() else None


@pytest.mark.macos_tier
@pytest.mark.skipif(
    _apple_git() is None,
    reason="Apple's git shim is macOS's, and needs Xcode or its Command Line Tools",
)
@pytest.mark.usefixtures("fresh_stop", "fresh_git_lookup")
def test_a_stop_knows_apple_git_by_the_tool_its_shim_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``/usr/bin/git`` on macOS is a shim that execs the selected developer tool's Git.

    Within milliseconds the kernel names that Git, not ``/usr/bin/git``, so a stop that
    knew only the launch file would leave a stuck start of it once the shim had handed
    over. Darwin retains the session across this exec.
    """

    monkeypatch.setenv("PATH", f"/usr/bin{os.pathsep}{os.environ['PATH']}")
    assert process_module.git_executable() == "/usr/bin/git"
    held = _HeldSpawn(monkeypatch)
    pid_file = tmp_path / "helper.pid"

    async def scenario() -> bool:
        task = asyncio.ensure_future(
            run_git(_alias_args(pid_file), cwd=tmp_path, policy=ACQUISITION_POLICY)
        )
        await held_until(held.started, 30)
        pid = held.procs[0].pid
        await asyncio.to_thread(_wait_for_pid, pid_file)
        process_module.stop_process_groups()
        killed = await asyncio.to_thread(_group_gone_within, pid)
        if not killed:
            os.killpg(pid, signal.SIGKILL)
        held.release.set()
        await _end(task)
        return killed

    assert asyncio.run(asyncio.wait_for(scenario(), timeout=50))


# The alias's foreground interpreter forks a child and exits. Its child keeps the
# output pipes and fetch lock open, waits for proof of the original Git's reap, then
# forks the final helper. The server never learns that helper's PID.
_FORK_AFTER_REAP = """
import os, sys, time
from pathlib import Path

root = Path(sys.argv[1])
if os.fork():
    os._exit(0)
while not (root / "leader-reaped").exists():
    time.sleep(0.005)
if os.fork():
    os._exit(0)
(root / "late-helper.tmp").write_text(str(os.getpid()))
os.replace(root / "late-helper.tmp", root / "late-helper")
while not (root / "release").exists():
    time.sleep(0.05)
"""

_REAPED_GROUP_DRIVER = """
import asyncio, fcntl, os, shlex, sys
from pathlib import Path
from unittest.mock import patch
from metabrowser.git import process

async def main():
    root = Path(sys.argv[1])
    lock = os.open(root / "fetch.lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(lock, fcntl.LOCK_EX)
    alias = "alias.late=!" + shlex.join([sys.executable, str(root / "forker.py"), str(root)])
    spawned = asyncio.Future()
    original = process.spawn_git_process
    async def observe(*args, **kwargs):
        proc = await original(*args, **kwargs)
        spawned.set_result(proc)
        return proc
    with patch.object(process, "spawn_git_process", observe):
        run = asyncio.create_task(process.run_git(["-c", alias, "late"], cwd=root,
                                  policy=process.ACQUISITION_POLICY, pass_fds=(lock,)))
        proc = await spawned
    os.close(lock)
    while proc.returncode is None:
        await asyncio.sleep(0.005)
    assert proc.returncode == 0
    (root / "leader-reaped").write_text(str(proc.pid))
    while not (root / "late-helper").exists():
        await asyncio.sleep(0.005)
    if sys.argv[2] == "hard-exit":
        os._exit(37)
    run.cancel()
    try:
        await run
    except asyncio.CancelledError:
        pass
    else:
        raise AssertionError("the acquisition did not cancel")

asyncio.run(asyncio.wait_for(main(), timeout=25))
"""


@pytest.mark.macos_tier
@pytest.mark.skipif(sys.platform != "darwin", reason="Darwin session guardian")
@pytest.mark.parametrize("stop", ["normal-cleanup", "hard-exit"])
def test_a_peer_born_after_git_is_reaped_loses_its_lock(tmp_path: Path, stop: str) -> None:
    """A saved PGID cannot authorize this kill. Only the guardian still pins the session."""
    (tmp_path / "forker.py").write_text(_FORK_AFTER_REAP, encoding="utf-8")
    lock = tmp_path / "fetch.lock"
    peer_file = tmp_path / "late-helper"
    sibling = subprocess.Popen(["/bin/sleep", "120"], start_new_session=True)
    try:
        driver = subprocess.run(
            [sys.executable, "-c", _REAPED_GROUP_DRIVER, str(tmp_path), stop],
            capture_output=True,
            timeout=35,
            check=False,
        )
        assert driver.returncode == (37 if stop == "hard-exit" else 0), driver.stderr
        leader = int((tmp_path / "leader-reaped").read_text())
        peer = int(peer_file.read_text())
        assert _gone_within(peer), "a peer born after Git was reaped survived"
        assert _lock_free_within(lock)
        assert sibling.poll() is None
        deadline = time.monotonic() + 5
        while True:
            try:
                os.killpg(leader, 0)
            except ProcessLookupError:
                break
            except PermissionError:
                pass  # A zombie-only group still exists on Darwin.
            assert time.monotonic() < deadline, "the original group still exists"
            time.sleep(0.01)
    finally:
        sibling.kill()
        sibling.wait()
        (tmp_path / "release").touch()


_STREAMING_EXIT_DRIVER = """
import asyncio, os, shlex, sys
from pathlib import Path
from metabrowser.git.process import ACQUISITION_POLICY, spawn_git_process, terminate_git_process

async def main():
    root = Path(sys.argv[1])
    ready = root / "helper"
    go = root / "go"
    alias = "alias.stream=!sleep 120 & echo $! > " + shlex.quote(str(ready))
    alias += "; while [ ! -f " + shlex.quote(str(go)) + " ]; do sleep 0.01; done"
    proc = await spawn_git_process(["-c", alias, "stream"], cwd=root, policy=ACQUISITION_POLICY)
    try:
        while not ready.exists() or not ready.read_text().strip():
            await asyncio.sleep(0.005)
        helper = int(ready.read_text())
        assert os.getpgid(helper) == proc.pid
        # Register the wait and both pipe drains while the foreground Git is
        # still alive. Its background child inherits both write ends.
        waiting = asyncio.gather(proc.wait(), proc.stdout.read(), proc.stderr.read())
        await asyncio.sleep(0)
        go.touch()
        status, stdout, stderr = await asyncio.wait_for(waiting, 5)
        assert status == 0, (status, stdout, stderr)
        async with asyncio.timeout(5):
            while True:
                try:
                    os.kill(helper, 0)
                except ProcessLookupError:
                    break
                await asyncio.sleep(0.005)
    finally:
        await terminate_git_process(proc)

asyncio.run(asyncio.wait_for(main(), 20))
"""


@pytest.mark.macos_tier
@pytest.mark.skipif(sys.platform != "darwin", reason="Darwin kernel leader-exit notification")
def test_a_normal_streaming_wait_ends_when_a_helper_inherits_the_pipes(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-c", _STREAMING_EXIT_DRIVER, str(tmp_path)],
        capture_output=True,
        timeout=25,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.macos_tier
@pytest.mark.skipif(sys.platform != "darwin", reason="Darwin exec-status protocol")
@pytest.mark.parametrize("mode", ["missing", "denied", "invalid"])
def test_guarded_exec_preserves_the_target_error(tmp_path: Path, mode: str) -> None:
    import errno

    tool = tmp_path / "tool"
    expected = {"missing": errno.ENOENT, "denied": errno.EACCES, "invalid": errno.ENOEXEC}[mode]
    if mode != "missing":
        tool.write_text("invalid executable format", encoding="utf-8")
        tool.chmod(0o755 if mode == "invalid" else 0o644)
    with pytest.raises(OSError) as error:
        asyncio.run(
            process_module.spawn_tool(
                (str(tool),),
                own_group=True,
                cwd=tmp_path,
                env=os.environ,
                stdin=None,
            )
        )
    assert error.value.errno == expected
    assert not process_module._GROUP_STOP.guardians


@pytest.mark.macos_tier
@pytest.mark.skipif(sys.platform != "darwin", reason="Darwin guardian output disposal")
def test_abandoning_output_after_normal_guardian_cleanup_closes_paused_pipe(tmp_path: Path) -> None:
    from metabrowser.git import darwin_group

    async def scenario() -> None:
        # A small reader limit makes a finite write fill asyncio's buffer but
        # fit in the kernel pipe, so the tool can exit without a reader.
        guard = darwin_group.Guardian()
        proc = await guard.start(
            (sys.executable, "-c", "import os;os.write(1, b'x' * 12288)"),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=1024,
            cwd=tmp_path,
        )
        guard.release_on_exit(proc)
        async with asyncio.timeout(5):
            while guard.proc is not None:  # noqa: ASYNC110 - observe natural completion
                await asyncio.sleep(0.005)
        assert proc.stdout is not None
        assert not proc.stdout.at_eof(), "buffered bytes are still the streaming caller's"
        await process_module.terminate_git_process(proc)
        assert proc.stdout.at_eof(), "explicit abandonment must release the retained pipe"

    asyncio.run(scenario())


@pytest.mark.macos_tier
@pytest.mark.skipif(sys.platform != "darwin", reason="Darwin guardian protocol descriptors")
def test_closed_lock_fd_cannot_become_the_guardians_lifeline(tmp_path: Path) -> None:
    import errno

    async def scenario() -> None:
        # The guardian's first pipe will reuse this pair. The supplied write
        # number no longer belongs to the caller: the tool must never receive it.
        read, stale = os.pipe()
        os.close(read)
        os.close(stale)
        marker = tmp_path / "executed"
        with pytest.raises(OSError) as error:
            await process_module.spawn_tool(
                (sys.executable, "-c", "from pathlib import Path; Path('executed').touch()"),
                own_group=True,
                cwd=tmp_path,
                env=os.environ,
                stdin=None,
                pass_fds=(stale,),
            )
        assert error.value.errno == errno.EBADF
        assert not marker.exists()
        assert not process_module._GROUP_STOP.guardians

    asyncio.run(scenario())
