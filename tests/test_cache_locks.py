"""The cache lock hierarchy, side locks, and the application-home probe.

Every home is a temporary directory. Cross-process rules are exercised with real child
interpreters, because an in-process thread shares the process's lock ownership in ways a
second process does not.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import stat
import subprocess
import sys
import textwrap
import threading
import types
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

import pytest

from metabrowser.cache import locks, probe
from metabrowser.cache.locks import (
    CacheLock,
    HeldLock,
    LockBusyError,
    LockKind,
    LockOrder,
    LockOrderError,
    application_cache_lock,
    held_locks,
    repository_store_lock,
    require_no_hierarchy_locks,
    source_alias_lock,
    staging_entry_lock,
)
from metabrowser.home import (
    PrivateStorageError,
    PrivateStorageViolation,
    ensure_home,
    open_private_file,
)
from tests.child_io import read_line
from tests.full_of_open_files import run_full_of_open_files

pytestmark = pytest.mark.skipif(os.name != "posix", reason="cache locks are BSD flock locks")
fcntl = pytest.importorskip("fcntl")

STORE_A = "github-com-acme-alpha-aaaaaaaaaaa"
STORE_B = "github-com-acme-beta-bbbbbbbbbbb"
SLUG_A = "github-com-acme-alpha-01234567890"
SLUG_B = "github-com-acme-beta-01234567890"
CHILD_TIMEOUT = 30.0


@pytest.fixture
def home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    ensure_home(home)
    return home


@pytest.fixture(autouse=True)
def no_leaked_locks() -> Generator[None]:
    yield
    assert held_locks() == ()


def _descriptor(lock: CacheLock) -> int:
    fd = lock._fd  # pyright: ignore[reportPrivateUsage]
    assert fd is not None
    return fd


def _mode(path: Path) -> int:
    return stat.S_IMODE(os.lstat(path).st_mode)


class _Holder:
    """A child interpreter that takes one lock, reports it, and waits to be told or killed."""

    def __init__(self, home: Path, acquire: str) -> None:
        script = textwrap.dedent(
            f"""
            import sys
            from pathlib import Path
            from metabrowser.cache import locks
            home = Path(sys.argv[1])
            lock = {acquire}
            print("held", flush=True)
            sys.stdin.readline()
            lock.release()
            print("released", flush=True)
            """
        )
        self.process = subprocess.Popen(
            [sys.executable, "-c", script, str(home)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        line = read_line(self.process).strip()
        if line != "held":
            _, errors = self.process.communicate(timeout=CHILD_TIMEOUT)
            pytest.fail(f"lock holder did not start: {line!r} {errors}")

    def release(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write("\n")
        self.process.stdin.flush()
        assert read_line(self.process).strip() == "released"
        self.process.communicate(timeout=CHILD_TIMEOUT)

    def kill(self) -> None:
        self.process.send_signal(signal.SIGKILL)
        self.process.communicate(timeout=CHILD_TIMEOUT)


# ── Order ──────────────────────────────────────────────────────────


def test_hierarchy_locks_are_taken_in_rank_then_key_order(home: Path) -> None:
    with (
        application_cache_lock(home),
        source_alias_lock(home, SLUG_A),
        source_alias_lock(home, SLUG_B),
        repository_store_lock(home, STORE_A),
        repository_store_lock(home, STORE_B),
    ):
        assert [lock.kind for lock in held_locks()] == [
            LockKind.HOME,
            LockKind.SOURCE_ALIAS,
            LockKind.SOURCE_ALIAS,
            LockKind.REPOSITORY_STORE,
            LockKind.REPOSITORY_STORE,
        ]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (
            lambda home: repository_store_lock(home, STORE_A),
            lambda home: source_alias_lock(home, SLUG_A),
        ),
        (lambda home: source_alias_lock(home, SLUG_A), lambda home: application_cache_lock(home)),
        (lambda home: application_cache_lock(home), lambda home: application_cache_lock(home)),
        (
            lambda home: repository_store_lock(home, STORE_B),
            lambda home: repository_store_lock(home, STORE_A),
        ),
        (
            lambda home: repository_store_lock(home, STORE_A),
            lambda home: repository_store_lock(home, STORE_A),
        ),
    ],
    ids=[
        "store-before-alias",
        "home-under-alias",
        "home-twice",
        "stores-descending",
        "store-reentry",
    ],
)
def test_out_of_order_acquisition_is_refused_before_any_lock_is_taken(
    home: Path,
    first: Callable[[Path], CacheLock],
    second: Callable[[Path], CacheLock],
) -> None:
    with first(home):
        before = held_locks()
        with pytest.raises(LockOrderError):
            second(home)
        assert held_locks() == before


def test_network_work_is_refused_while_a_hierarchy_lock_is_held(home: Path) -> None:
    require_no_hierarchy_locks("fetch")
    with staging_entry_lock(home, "acquire-1"):
        require_no_hierarchy_locks("fetch")
        with repository_store_lock(home, STORE_A), pytest.raises(LockOrderError, match="fetch"):
            require_no_hierarchy_locks("fetch")


def test_locks_can_be_released_out_of_order_and_retaken(home: Path) -> None:
    alias = source_alias_lock(home, SLUG_A)
    store = repository_store_lock(home, STORE_A)
    alias.release()
    assert held_locks() == (HeldLock(LockKind.REPOSITORY_STORE, STORE_A),)
    store.release()
    store.release()
    with repository_store_lock(home, STORE_A), repository_store_lock(home, STORE_B):
        pass


def test_the_order_is_per_thread(home: Path) -> None:
    ready = threading.Event()
    done = threading.Event()
    outcome: list[BaseException | None] = []

    def other_thread() -> None:
        try:
            with application_cache_lock(home, blocking=False):
                ready.set()
                done.wait(CHILD_TIMEOUT)
            outcome.append(None)
        except BaseException as error:
            ready.set()
            outcome.append(error)

    with repository_store_lock(home, STORE_A):
        thread = threading.Thread(target=other_thread)
        thread.start()
        assert ready.wait(CHILD_TIMEOUT)
        done.set()
        thread.join(CHILD_TIMEOUT)
    assert not thread.is_alive()
    assert outcome == [None]


def test_a_worker_thread_is_its_own_holder_and_still_refuses_descending_locks(
    home: Path,
) -> None:
    """A locked section moved off the event loop is not exempt from the order.

    Blocking sections run through a worker thread so a ``flock`` never spans an
    ``await``. The worker is a holder like any other: it starts with nothing held, and
    a genuine descent within it is still refused before a descriptor is opened.
    """

    def take_then_descend() -> tuple[HeldLock, ...]:
        assert held_locks() == ()
        with repository_store_lock(home, STORE_B):
            with pytest.raises(LockOrderError, match="ascending key order"):
                repository_store_lock(home, STORE_A)
            with pytest.raises(LockOrderError, match="narrower"):
                source_alias_lock(home, SLUG_A)
            return held_locks()

    async def in_a_worker() -> tuple[HeldLock, ...]:
        # Only a non-blocking attempt may run on the loop thread itself.
        with source_alias_lock(home, SLUG_B, blocking=False):
            return await asyncio.to_thread(take_then_descend)

    assert asyncio.run(in_a_worker()) == (HeldLock(LockKind.REPOSITORY_STORE, STORE_B),)


@pytest.mark.parametrize(
    "call",
    [
        lambda home: source_alias_lock(home, "Not-A-Slug"),
        lambda home: repository_store_lock(home, "../" + "a" * 61),
        lambda home: staging_entry_lock(home, "../escape"),
    ],
)
def test_lock_keys_cannot_name_paths_outside_their_directory(
    home: Path, call: Callable[[Path], CacheLock]
) -> None:
    with pytest.raises(ValueError, match="invalid"):
        call(home)


# ── Descriptors and exclusion ──────────────────────────────────────


def test_a_second_process_cannot_take_a_held_lock_until_its_holder_dies(home: Path) -> None:
    holder = _Holder(home, f"locks.repository_store_lock(home, {STORE_A!r})")
    try:
        with pytest.raises(LockBusyError):
            repository_store_lock(home, STORE_A, blocking=False)
        holder.kill()
        lock = repository_store_lock(home, STORE_A)
        lock.release()
    finally:
        if holder.process.poll() is None:
            holder.kill()


def test_a_waiter_on_a_replaced_lock_file_retries_on_the_new_file(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = repository_store_lock(home, STORE_A)
    real_open = locks._open_lock_file  # pyright: ignore[reportPrivateUsage]
    opens: list[str] = []

    def counting_open(home: Path, relative_path: str) -> int:
        opens.append(threading.current_thread().name)
        return real_open(home, relative_path)

    monkeypatch.setattr(locks, "_open_lock_file", counting_open)
    real_flock = locks._flock  # pyright: ignore[reportPrivateUsage]
    at_flock = threading.Event()

    def observed_flock(fd: int, operation: int, path: Path) -> bool:
        if threading.current_thread().name == "waiter":
            at_flock.set()
        return real_flock(fd, operation, path)

    monkeypatch.setattr(locks, "_flock", observed_flock)
    acquired: list[CacheLock] = []

    def wait_for_lock() -> None:
        acquired.append(repository_store_lock(home, STORE_A))

    thread = threading.Thread(target=wait_for_lock, name="waiter")
    thread.start()
    # The waiter has opened the old file and is at its flock. Whether the removal
    # lands before or during that call, the descriptor names the old file, which is
    # what makes it retry; no pause is needed to tell the two apart.
    assert at_flock.wait(20), "the waiter never reached its flock"
    assert opens == ["waiter"]
    first.remove_lock_file()
    thread.join(CHILD_TIMEOUT)
    assert not thread.is_alive()
    assert len(acquired) == 1
    second = acquired[0]
    try:
        assert opens == ["waiter", "waiter"]
        current = os.lstat(second.path).st_ino
        assert os.fstat(_descriptor(second)).st_ino == current
    finally:
        # Released from a different thread than the one that acquired it.
        second.release()


def test_a_staging_liveness_lock_never_blocks(home: Path) -> None:
    holder_lock = staging_entry_lock(home, "acquire-1")
    outcome: list[BaseException | None] = []

    def other_thread() -> None:
        try:
            staging_entry_lock(home, "acquire-1").release()
            outcome.append(None)
        except BaseException as error:
            outcome.append(error)

    thread = threading.Thread(target=other_thread)
    thread.start()
    thread.join(CHILD_TIMEOUT)
    assert not thread.is_alive()
    holder_lock.release()
    assert len(outcome) == 1 and isinstance(outcome[0], LockBusyError)


def test_a_lock_file_that_was_shared_is_replaced_under_its_old_lock(home: Path) -> None:
    lock = repository_store_lock(home, STORE_A)
    path = lock.path
    lock.release()
    path.chmod(0o644)
    shared_inode = os.lstat(path).st_ino

    with repository_store_lock(home, STORE_A) as replaced:
        assert os.lstat(path).st_ino != shared_inode
        assert _mode(path) == 0o600
        assert os.fstat(_descriptor(replaced)).st_ino == os.lstat(path).st_ino


def test_a_shared_lock_file_held_by_another_process_is_refused_untouched(home: Path) -> None:
    lock = repository_store_lock(home, STORE_A)
    path = lock.path
    lock.release()
    path.chmod(0o644)
    shared_inode = os.lstat(path).st_ino
    # Stands in for another principal who opened the file while it was shared.
    foreign = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(foreign, fcntl.LOCK_EX)
        with pytest.raises(PrivateStorageError) as refused:
            repository_store_lock(home, STORE_A, blocking=False)
        assert refused.value.violation is PrivateStorageViolation.UNVERIFIABLE
        assert os.lstat(path).st_ino == shared_inode
        assert _mode(path) == 0o644
    finally:
        os.close(foreign)


def test_lock_files_live_only_under_cache_locks(home: Path) -> None:
    with (
        application_cache_lock(home) as home_lock,
        source_alias_lock(home, SLUG_A) as alias,
        repository_store_lock(home, STORE_A) as store,
    ):
        paths = [home_lock.relative_path, alias.relative_path, store.relative_path]
    with staging_entry_lock(home, "acquire-1") as staging:
        paths.append(staging.relative_path)
    assert all(path.startswith("locks/") for path in paths)
    assert all(_mode(home / path) == 0o600 for path in paths)


# ── Lock order state machine ───────────────────────────────────────


def test_lock_order_releases_the_named_lock() -> None:
    order = LockOrder()
    order.check(LockKind.SOURCE_ALIAS, SLUG_A, blocking=True)
    order.acquired(LockKind.SOURCE_ALIAS, SLUG_A)
    with pytest.raises(LockOrderError, match="not held"):
        order.released(LockKind.REPOSITORY_STORE, STORE_A)
    order.released(LockKind.SOURCE_ALIAS, SLUG_A)
    assert order.snapshot() == ()


# ── Probe ──────────────────────────────────────────────────────────


def test_a_local_home_passes_the_probe_once_per_process(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = probe.probe_application_cache(home, force=True)

    # APFS was measured to honor renamex_np(RENAME_EXCL); a Linux file system may answer
    # renameat2(RENAME_NOREPLACE) with EINVAL, and publication then relies on its check.
    if sys.platform == "darwin":
        assert report.no_replace_rename is True
    assert list((home / "staging").iterdir()) == []
    assert list((home / "locks/staging").iterdir()) == []

    def must_not_rerun(_home: Path) -> probe.ProbeReport:
        raise AssertionError("the probe ran twice for one home")

    monkeypatch.setattr(probe, "_probe", must_not_rerun)
    assert probe.probe_application_cache(home) == report


def _record_lock_shim() -> types.SimpleNamespace:
    """``flock`` implemented with POSIX record locks, as some network file systems do."""

    def flock(fd: int, operation: int) -> None:
        fcntl.lockf(fd, operation)

    return types.SimpleNamespace(
        flock=flock,
        LOCK_EX=fcntl.LOCK_EX,
        LOCK_SH=fcntl.LOCK_SH,
        LOCK_NB=fcntl.LOCK_NB,
        LOCK_UN=fcntl.LOCK_UN,
    )


_RECORD_LOCK_CHILD = probe._CHILD_SCRIPT.replace(  # pyright: ignore[reportPrivateUsage]
    "fcntl.flock(fd,", "fcntl.lockf(fd,"
).replace("os.O_RDONLY | os.O_NOFOLLOW", "os.O_RDWR | os.O_NOFOLLOW")


def test_a_home_whose_locks_vanish_when_a_descriptor_closes_is_refused(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(probe, "fcntl", _record_lock_shim())
    monkeypatch.setattr(probe, "_CHILD_SCRIPT", _RECORD_LOCK_CHILD)

    with pytest.raises(PrivateStorageError, match="unrelated descriptor") as refused:
        probe.probe_application_cache(home, force=True)

    assert refused.value.violation is PrivateStorageViolation.UNVERIFIABLE


def test_record_locks_that_survive_every_close_are_still_refused_in_process(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no unrelated close, record locks pass the cross-process exclusion check.

    They are still refused, because a record lock never contends with another lock the
    same process holds, which the separate-descriptor check detects.
    """

    monkeypatch.setattr(probe, "fcntl", _record_lock_shim())
    monkeypatch.setattr(probe, "_CHILD_SCRIPT", _RECORD_LOCK_CHILD)
    real_open = open_private_file

    def open_without_an_unrelated_descriptor(
        home: Path, relative: str, flags: int, **kwargs: Any
    ) -> int:
        if flags == os.O_RDONLY:
            # Any close of a descriptor for the lock file would drop a record lock.
            return os.open(os.devnull, os.O_RDONLY)
        return real_open(home, relative, flags, **kwargs)

    monkeypatch.setattr(probe, "open_private_file", open_without_an_unrelated_descriptor)
    asked: list[str] = []
    real_ask = probe._Child.ask  # pyright: ignore[reportPrivateUsage]

    def recording_ask(child: Any, request: str) -> str:
        answer = real_ask(child, request)
        asked.append(f"{request}={answer}")
        return answer

    monkeypatch.setattr(probe._Child, "ask", recording_ask)  # pyright: ignore[reportPrivateUsage]

    with pytest.raises(PrivateStorageError, match="separate descriptor"):
        probe.probe_application_cache(home, force=True)

    assert asked == ["try=busy"]


def test_a_home_whose_locks_do_not_exclude_another_process_is_refused(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shim = _record_lock_shim()
    shim.flock = lambda _fd, _operation: None
    monkeypatch.setattr(probe, "fcntl", shim)

    with pytest.raises(PrivateStorageError, match="second process took a lock"):
        probe.probe_application_cache(home, force=True)


def test_a_home_whose_rename_replaces_an_existing_entry_is_refused(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def replacing_rename(source: Path, target: Path) -> bool:
        if target.is_dir():
            os.rmdir(target)
        os.replace(source, target)
        return True

    monkeypatch.setattr(probe, "rename_without_replacing", replacing_rename)

    with pytest.raises(PrivateStorageError, match="replaced an existing entry"):
        probe.probe_application_cache(home, force=True)


def test_a_refused_home_is_probed_again_next_time(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(probe, "rename_without_replacing", lambda _s, _t: True)
        with pytest.raises(PrivateStorageError):
            probe.probe_application_cache(home, force=True)
    assert probe.probe_application_cache(home).no_replace_rename in {True, False}


# Whatever the probe opens in a process full of open files, its pipe to the second
# process among them, has a number ``select`` refuses.
_PROBES_THE_HOME = r"""
import json, sys
from pathlib import Path
from metabrowser.cache import probe

report = probe.probe_application_cache(Path(sys.argv[1]), force=True)
print(json.dumps({"no_replace_rename": report.no_replace_rename}))
"""


def test_a_process_with_more_files_open_than_select_can_wait_on_passes_the_probe(
    home: Path,
) -> None:
    """The probe's wait for its second process has no ceiling on the descriptor's number.

    A server opens the cache with whatever it already holds open. With every number
    ``select`` accepts taken, a wait through ``select`` raised ``ValueError`` out of the
    probe, which remembered nothing, so each later open of the cache failed the same way.
    Such a process is answered as this one is, which has few files open.
    """

    done = run_full_of_open_files(_PROBES_THE_HOME, str(home))
    assert done.returncode == 0, done.stderr
    here = probe.probe_application_cache(home, force=True)
    assert json.loads(done.stdout) == {"no_replace_rename": here.no_replace_rename}


def test_lock_open_retries_when_entry_is_replaced_during_verification(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A concurrent sweep unlinking a freshly created lock file during verification is retried."""
    from metabrowser.home import PrivateStorageLocation, open_private_file

    real_open = open_private_file
    attempts = 0

    def racing_open(target_home: Path, relative_path: str, flags: int, **kwargs: Any) -> int:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise PrivateStorageError(
                PrivateStorageViolation.UNVERIFIABLE,
                PrivateStorageLocation.ENTRY,
                target_home / relative_path,
                detail="it was replaced while it was being checked",
                replaced=True,
            )
        return real_open(target_home, relative_path, flags, **kwargs)

    monkeypatch.setattr(locks, "open_private_file", racing_open)
    lock = staging_entry_lock(home, "acquire-raced")
    try:
        assert attempts == 2
        assert os.fstat(_descriptor(lock)).st_ino == os.lstat(lock.path).st_ino
    finally:
        lock.remove_lock_file()


def test_open_lock_file_exhausts_identity_attempts_on_persistent_replacement(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Persistent replacement during lock verification fails closed at _IDENTITY_ATTEMPTS."""
    from metabrowser.home import PrivateStorageLocation

    attempts = 0

    def always_replaced(target_home: Path, relative_path: str, flags: int, **kwargs: Any) -> int:
        nonlocal attempts
        attempts += 1
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE,
            PrivateStorageLocation.ENTRY,
            target_home / relative_path,
            detail="it was replaced while it was being checked",
            replaced=True,
        )

    monkeypatch.setattr(locks, "open_private_file", always_replaced)
    with pytest.raises(PrivateStorageError, match="kept being replaced") as exc_info:
        staging_entry_lock(home, "acquire-exhausted")
    assert exc_info.value.violation is PrivateStorageViolation.UNVERIFIABLE
    assert attempts == locks._IDENTITY_ATTEMPTS  # pyright: ignore[reportPrivateUsage]


def test_replace_shared_lock_file_tolerates_vanish_and_replacement_but_refuses_other_errors(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_replace_shared_lock_file returns cleanly on vanish/replacement and re-raises hard errors."""
    from metabrowser.home import PrivateStorageLocation

    def vanish(*_args: Any, **_kwargs: Any) -> int:
        raise FileNotFoundError("gone")

    monkeypatch.setattr(locks, "open_private_file", vanish)
    locks._replace_shared_lock_file(  # pyright: ignore[reportPrivateUsage]
        home, "locks/staging/vanished.lock"
    )

    def replaced(target_home: Path, relative_path: str, *_args: Any, **_kwargs: Any) -> int:
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE,
            PrivateStorageLocation.ENTRY,
            target_home / relative_path,
            detail="replaced",
            replaced=True,
        )

    monkeypatch.setattr(locks, "open_private_file", replaced)
    locks._replace_shared_lock_file(  # pyright: ignore[reportPrivateUsage]
        home, "locks/staging/replaced.lock"
    )

    def symlink_error(target_home: Path, relative_path: str, *_args: Any, **_kwargs: Any) -> int:
        raise PrivateStorageError(
            PrivateStorageViolation.SYMLINK,
            PrivateStorageLocation.ENTRY,
            target_home / relative_path,
            detail="symbolic link",
            replaced=False,
        )

    monkeypatch.setattr(locks, "open_private_file", symlink_error)
    with pytest.raises(PrivateStorageError) as exc_info:
        locks._replace_shared_lock_file(  # pyright: ignore[reportPrivateUsage]
            home, "locks/staging/symlink.lock"
        )
    assert exc_info.value.violation is PrivateStorageViolation.SYMLINK


def test_concurrent_cold_publish_unattached_source_succeeds(tmp_path: Path) -> None:
    """Concurrent cold cache opens and unattached source claims never fail on sweep/tag races."""
    import concurrent.futures
    import functools

    from metabrowser.cache.acquire import publish_unattached_source
    from metabrowser.cache.urls import GitSource
    from metabrowser.storage_lease import bound_cache_worker, cache_use_scope

    source = GitSource("https", "url", "https://github.com/octo/demo")
    for trial in range(5):
        cold_home = tmp_path / f"cold-home-{trial}"
        with cache_use_scope():
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                worker = functools.partial(publish_unattached_source, source, cold_home)
                futures = [pool.submit(bound_cache_worker(worker)) for _ in range(4)]
                results = [future.result() for future in futures]
            assert len(set(results)) == 1
            first = results[0]
            assert first is not None
            published_home, slug = first
            assert (published_home / f"sources/{slug}/source.yml").is_file()
