"""file:// acquisition into staging: pack transport, no publication, no serving."""

from __future__ import annotations

import asyncio
import os
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest

from metabrowser.cache import acquire as acquire_module
from metabrowser.cache import pull_refs
from metabrowser.cache.acquire import (
    AcquisitionError,
    PartialCloneSourceError,
    ProgressReporter,
    PublishedSource,
    RemoteUnavailableError,
    StoreDamagedError,
    ValidationFailedError,
    acquire_into_staging,
    acquire_source,
    cached_source,
)
from metabrowser.cache.atomic import read_record, write_record_atomic
from metabrowser.cache.identity import (
    is_store_key,
    repository_store_id,
    source_identity,
    store_key_candidates,
    store_key_matches_identity,
)
from metabrowser.cache.layout import FutureLayoutFormatError, open_cache
from metabrowser.cache.locks import CacheLock, LockBusyError, LockKind, LockOrder, held_locks
from metabrowser.cache.paths import source_record, store_directory, store_record
from metabrowser.cache.reclaim import sweep_staging
from metabrowser.cache.records import (
    REPOSITORY_SOURCE_STATE_CONTRACT_ID,
    REPOSITORY_STORE_CONTRACT_ID,
    RepositorySourceState,
    RepositoryStore,
    StoreAcquisition,
)
from metabrowser.cache.urls import GitSource, classify_root_argument
from metabrowser.git.process import (
    _REPO_PINNING_GIT_VARS,
    UnsupportedGitVersionError,
    detect_git_version,
)
from metabrowser.home import ensure_private_directory
from tests.admitted_git import require_admitted_git, required_admitted_git
from tests.required_tools import needs_git, require_git


def _last_opened_at(home: Path, slug: str) -> str | None:
    try:
        record = read_record(
            home,
            source_record(slug, "state.yml"),
            REPOSITORY_SOURCE_STATE_CONTRACT_ID,
            shared="keep",
        )
    except FileNotFoundError:
        return None
    assert isinstance(record, RepositorySourceState)
    return record.last_opened_at


posix_only = pytest.mark.skipif(os.name != "posix", reason="owner-only cache is POSIX-only")
skip_as_root = pytest.mark.skipif(
    os.geteuid() == 0, reason="root is never denied by modes, so a denial cannot be staged"
)

pytestmark = needs_git


def _git_env(root: Path) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key not in _REPO_PINNING_GIT_VARS}
    env.update(
        {
            "GIT_AUTHOR_NAME": "Fixture Author",
            "GIT_AUTHOR_EMAIL": "author@example.invalid",
            "GIT_COMMITTER_NAME": "Fixture Author",
            "GIT_COMMITTER_EMAIL": "author@example.invalid",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
    )
    return env


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        env=_git_env(root),
    )


def _allow_installed_git(monkeypatch: pytest.MonkeyPatch) -> tuple[int, int, int]:
    """Exercise fetch on the installed Git, whatever its version, without admitting it.

    When the run names an admitted release (the CI ``admitted-git`` job), nothing
    is patched: the production floor itself must admit the Git on ``PATH``.
    """
    if required_admitted_git() is not None:
        return require_admitted_git()
    require_git()
    version, raw = detect_git_version()
    if version is None:
        pytest.fail(f"the installed Git's version is unparseable: {raw!r}")
    monkeypatch.setattr("metabrowser.cache.acquire.require_acquisition_git", lambda: version)
    # A refresh fetches from the same untrusted origin, so it checks the same floor.
    monkeypatch.setattr("metabrowser.cache.update.require_acquisition_git", lambda: version)
    return version


def _remove_owner_write(path: Path) -> None:
    for root, _directories, _files in os.walk(path, topdown=False):
        os.chmod(root, 0o500)
    os.chmod(path, 0o500)


def _restore_owner_write(path: Path) -> None:
    for root, _directories, _files in os.walk(path, topdown=True):
        os.chmod(root, 0o700)
    os.chmod(path, 0o700)


def _file_source(path: Path) -> GitSource:
    classified = classify_root_argument(f"file://{path.resolve()}")
    assert isinstance(classified, GitSource)
    assert classified.transport == "file"
    return classified


def _origin(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    origin = tmp_path / "origin.git"
    work.mkdir()
    _git(work, "init", "-q", "-b", "topic")
    (work / "README").write_text("hello\n", encoding="utf-8")
    _git(work, "add", "README")
    _git(work, "commit", "-qm", "first")
    _git(work, "clone", "--bare", "--template=", "--", str(work), str(origin))
    return origin


@posix_only
def test_sha256_source_acquires_and_reopens_without_changing_object_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "topic", "--object-format=sha256")
    (work / "README").write_text("SHA-256 source\n")
    _git(work, "add", ".")
    _git(work, "commit", "-qm", "first")
    source = _file_source(work)
    home = tmp_path / "home"
    published = asyncio.run(acquire_source(source, home=home))
    assert published.object_format == "sha256"
    assert len(published.default_revision) == 64
    _git(published.git_dir, "cat-file", "-e", published.default_revision)
    assert asyncio.run(acquire_source(source, home=home)) == published


@posix_only
def test_racing_acquisitions_return_the_selected_stores_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    source = _file_source(origin)
    home = tmp_path / "home"
    with asyncio.run(acquire_into_staging(source, home=home)) as first:
        work = tmp_path / "work"
        (work / "second").write_text("second revision\n")
        _git(work, "add", ".")
        _git(work, "commit", "-qm", "second")
        _git(work, "push", str(origin), "topic")
        with asyncio.run(acquire_into_staging(source, home=home)) as second:
            assert second.default_revision != first.default_revision
            winner = acquire_module.publish_from_staging(first)
            reused = acquire_module.publish_from_staging(second)
    assert reused == winner
    _git(reused.git_dir, "cat-file", "-e", reused.default_revision)
    assert asyncio.run(acquire_source(source, home=home)) == winner


@posix_only
def test_exact_pull_fetch_waiter_reuses_the_commit_under_the_fetch_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    work = tmp_path / "work"
    home = tmp_path / "home"
    published = asyncio.run(acquire_source(_file_source(origin), home=home))
    (work / "README").write_text("PR head\n")
    _git(work, "add", "README")
    _git(work, "commit", "-qm", "pull")
    _git(work, "push", str(origin), "HEAD:refs/pull/7/head")
    head = subprocess.check_output(
        ["git", "-C", str(work), "rev-parse", "HEAD"],
        env=_git_env(work),
        text=True,
    ).strip()

    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        fetching, busy, finish = asyncio.Event(), asyncio.Event(), asyncio.Event()
        real_git = pull_refs.run_git
        real_claim = pull_refs._claim_fetch_lock
        fetches = 0

        async def delayed_fetch(args: list[str], **kwargs: Any) -> bytes:
            nonlocal fetches
            if "fetch" in args:
                fetches += 1
                fetching.set()
                await asyncio.wait_for(finish.wait(), 10)
            return await real_git(args, **kwargs)

        def observed_claim(source: PublishedSource, owner: LockOrder) -> CacheLock:
            try:
                return real_claim(source, owner)
            except LockBusyError:
                loop.call_soon_threadsafe(busy.set)
                raise

        monkeypatch.setattr(pull_refs, "run_git", delayed_fetch)
        monkeypatch.setattr(pull_refs, "_claim_fetch_lock", observed_claim)
        async with asyncio.TaskGroup() as tasks:
            leader = tasks.create_task(pull_refs.fetch_pull_head(published, 7, expected_head=head))
            await asyncio.wait_for(fetching.wait(), 10)
            waiter = tasks.create_task(pull_refs.fetch_pull_head(published, 7, expected_head=head))
            await asyncio.wait_for(busy.wait(), 10)
            finish.set()
        assert leader.result() == waiter.result() == head
        assert fetches == 1

    asyncio.run(scenario())


@posix_only
def test_several_pull_heads_arrive_in_one_fetch_and_compare_from_the_base_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The prefetch's lists: every head the store lacks, and the base branch, in one command."""
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    work = tmp_path / "work"
    home = tmp_path / "home"
    published = asyncio.run(acquire_source(_file_source(origin), home=home))
    base = subprocess.check_output(
        ["git", "-C", str(work), "rev-parse", "HEAD"], env=_git_env(work), text=True
    ).strip()
    # The branch `_origin` makes, which the mirror keeps.
    branch = "topic"
    heads: dict[int, str] = {}
    for number in (7, 9):
        _git(work, "checkout", "-q", "--detach", base)
        (work / f"pull-{number}").write_text(f"{number}\n")
        _git(work, "add", f"pull-{number}")
        _git(work, "commit", "-qm", f"pull {number}")
        _git(work, "push", "-q", str(origin), f"HEAD:refs/pull/{number}/head")
        heads[number] = subprocess.check_output(
            ["git", "-C", str(work), "rev-parse", "HEAD"], env=_git_env(work), text=True
        ).strip()

    async def scenario() -> list[pull_refs.PullEndpoints | None]:
        assert not any([await pull_refs.has_commit(published, head) for head in heads.values()])
        assert await pull_refs.commits_present(published, [*heads.values(), base]) == {base}
        real_git = pull_refs.run_git
        fetches: list[list[str]] = []

        async def counted(args: list[str], **kwargs: Any) -> bytes:
            if "fetch" in args:
                fetches.append(args)
            return await real_git(args, **kwargs)

        monkeypatch.setattr(pull_refs, "run_git", counted)
        await pull_refs.fetch_pull_heads(published, [7, 9, 7], base_branches=[branch, branch])
        assert len(fetches) == 1
        # One process answers for every head, and a name that is not a full ID is no commit.
        assert await pull_refs.commits_present(
            published, [*heads.values(), heads[7], "HEAD", "0" * 40]
        ) == set(heads.values())
        assert fetches[0][-3:] == [
            "+refs/pull/7/head:refs/pull/7/head",
            "+refs/pull/9/head:refs/pull/9/head",
            f"+refs/heads/{branch}:refs/remotes/origin/{branch}",
        ]
        return [
            await pull_refs.branch_endpoints(published, head=head, base_branch=branch)
            for head in heads.values()
        ] + [await pull_refs.branch_endpoints(published, head=heads[7], base_branch="absent")]

    *found, absent = asyncio.run(scenario())
    assert [(ends.base, ends.head) for ends in found if ends is not None] == [
        (base, heads[7]),
        (base, heads[9]),
    ]
    assert absent is None


@posix_only
def test_an_ordinary_non_bare_clone_acquires_through_its_own_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clone also advertises ``refs/remotes/origin/HEAD``; only ``HEAD`` names the branch."""
    _allow_installed_git(monkeypatch)
    upstream = _origin(tmp_path)
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "-q", "--template=", "--", str(upstream), str(clone))
    _git(clone, "checkout", "-q", "-b", "local-work")
    advertised = subprocess.run(
        ["git", "ls-remote", "--symref", "--", str(clone), "HEAD"],
        check=True,
        capture_output=True,
        env=_git_env(clone),
        text=True,
    ).stdout
    assert "ref: refs/remotes/origin/topic\trefs/remotes/origin/HEAD" in advertised
    published = asyncio.run(acquire_source(_file_source(clone), home=tmp_path / "home"))
    assert published.default_remote_ref == "refs/remotes/origin/local-work"
    _git(published.git_dir, "cat-file", "-e", published.default_revision)


def _rev_parse(root: Path, revision: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", revision],
        check=True,
        capture_output=True,
        env=_git_env(root),
        text=True,
    ).stdout.strip()


@posix_only
def test_a_hostile_symref_named_head_does_not_choose_the_published_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    hostile = tmp_path / "hostile"
    hostile.mkdir()
    _git(hostile, "init", "-q", "-b", "trunk")
    (hostile / "README").write_text("trunk\n", encoding="utf-8")
    _git(hostile, "add", "README")
    _git(hostile, "commit", "-qm", "trunk commit")
    _git(hostile, "checkout", "-q", "-b", "decoy")
    (hostile / "other").write_text("decoy\n", encoding="utf-8")
    _git(hostile, "add", "other")
    _git(hostile, "commit", "-qm", "decoy commit")
    _git(hostile, "checkout", "-q", "trunk")
    _git(hostile, "symbolic-ref", "refs/heads/zz/HEAD", "refs/heads/decoy")
    published = asyncio.run(acquire_source(_file_source(hostile), home=tmp_path / "home"))
    assert published.default_remote_ref == "refs/remotes/origin/trunk"
    assert published.default_revision == _rev_parse(hostile, "refs/heads/trunk")
    assert _rev_parse(published.git_dir, published.default_remote_ref) == (
        published.default_revision
    )


@posix_only
def test_a_default_branch_that_does_not_resolve_to_the_observed_head_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The origin moves its branch after HEAD was observed and before the fetch."""
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    work = tmp_path / "work"
    home = tmp_path / "home"
    real_run = acquire_module._run

    async def move_branch_after_observation(
        args: list[str],
        *,
        cwd: Path | None = None,
        git_dir: Path | None = None,
        timeout_s: float | None = None,
        on_progress: ProgressReporter | None = None,
        pass_fds: tuple[int, ...] = (),
    ) -> bytes:
        result = await real_run(
            args,
            cwd=cwd,
            git_dir=git_dir,
            timeout_s=timeout_s,
            on_progress=on_progress,
            pass_fds=pass_fds,
        )
        if "ls-remote" in args:
            _git(work, "commit", "-q", "--allow-empty", "-m", "moved")
            _git(work, "push", "-q", str(origin), "topic")
        return result

    monkeypatch.setattr(acquire_module, "_run", move_branch_after_observation)
    with pytest.raises(ValidationFailedError, match="default branch"):
        asyncio.run(acquire_source(_file_source(origin), home=home))
    assert list((home / "staging").iterdir()) == []
    assert list((home / "sources").iterdir()) == []
    assert list((home / "repos").iterdir()) == []


@posix_only
def test_ambient_git_variables_do_not_steer_an_acquisition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An allowlist naming only https would refuse file://; reftable would change the store."""
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "https")
    monkeypatch.setenv("GIT_DEFAULT_REF_FORMAT", "reftable")
    published = asyncio.run(acquire_source(_file_source(origin), home=tmp_path / "home"))
    config = (published.git_dir / "config").read_text(encoding="utf-8").lower()
    assert "refstorage" not in config
    assert not (published.git_dir / "reftable").exists()


@posix_only
@pytest.mark.parametrize("nested", ["nested-home", "."])
def test_a_repository_enclosing_the_cache_home_does_not_rewrite_the_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, nested: str
) -> None:
    """A repository around the home, or the home itself, must not lend its config."""
    _allow_installed_git(monkeypatch)
    real = _origin(tmp_path)
    decoy = tmp_path / "decoy"
    decoy.mkdir()
    _git(decoy, "init", "-q", "-b", "decoy-branch")
    _git(decoy, "commit", "-q", "--allow-empty", "-m", "decoy")
    outer = tmp_path / "outer"
    outer.mkdir(mode=0o700)
    _git(outer, "init", "-q", "-b", "main")
    source = _file_source(real)
    _git(outer, "config", f"url.file://{decoy.resolve()}.insteadOf", source.normalized)
    published = asyncio.run(acquire_source(source, home=outer / nested))
    assert published.default_remote_ref == "refs/remotes/origin/topic"
    assert published.default_revision == _rev_parse(real, "refs/heads/topic")


@posix_only
def test_a_detached_head_origin_is_refused_before_anything_is_fetched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    _origin(tmp_path)
    work = tmp_path / "work"
    _git(work, "checkout", "-q", "--detach")
    home = tmp_path / "home"
    commands: list[list[str]] = []
    real_run = acquire_module._run

    async def record(
        args: list[str],
        *,
        cwd: Path | None = None,
        git_dir: Path | None = None,
        timeout_s: float | None = None,
    ) -> bytes:
        commands.append(args)
        return await real_run(args, cwd=cwd, git_dir=git_dir, timeout_s=timeout_s)

    monkeypatch.setattr(acquire_module, "_run", record)
    with pytest.raises(ValidationFailedError, match="not a branch"):
        asyncio.run(acquire_source(_file_source(work), home=home))
    assert len(commands) == 1 and "ls-remote" in commands[0]
    assert list((home / "staging").iterdir()) == []


def _has_object(git_dir: Path, oid: str) -> bool:
    probe = subprocess.run(
        ["git", "--git-dir", str(git_dir), "cat-file", "-e", oid],
        check=False,
        capture_output=True,
        env=_git_env(git_dir) | {"GIT_NO_LAZY_FETCH": "1"},
    )
    return probe.returncode == 0


def _missing_objects(git_dir: Path) -> list[str]:
    listing = subprocess.run(
        ["git", "--git-dir", str(git_dir), "rev-list", "--objects", "--missing=print", "--all"],
        check=True,
        capture_output=True,
        env=_git_env(git_dir) | {"GIT_NO_LAZY_FETCH": "1"},
        text=True,
    ).stdout
    return [line for line in listing.splitlines() if line.startswith("?")]


@posix_only
def test_an_origin_that_allows_filters_is_still_acquired_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``old.txt`` lives only in history; a blobless clone of this origin would lack it."""
    _allow_installed_git(monkeypatch)
    origin = tmp_path / "long"
    origin.mkdir()
    _git(origin, "init", "-q", "-b", "topic")
    (origin / "README").write_text("hello\n", encoding="utf-8")
    (origin / "old.txt").write_text("only in history\n", encoding="utf-8")
    _git(origin, "add", ".")
    _git(origin, "commit", "-qm", "first")
    old_blob = _rev_parse(origin, "HEAD:old.txt")
    _git(origin, "rm", "-q", "old.txt")
    _git(origin, "commit", "-qm", "second")
    _git(origin, "config", "uploadpack.allowFilter", "true")
    _git(origin, "config", "uploadpack.allowAnySHA1InWant", "true")
    with asyncio.run(acquire_into_staging(_file_source(origin), home=tmp_path / "home")) as staged:
        assert _has_object(staged.git_dir, old_blob)
        assert _missing_objects(staged.git_dir) == []
        config = (staged.git_dir / "config").read_text(encoding="utf-8")
        assert "promisor" not in config
        assert "partialclonefilter" not in config.lower()


def _inodes(path: Path) -> set[int]:
    return {entry.stat().st_ino for entry in path.rglob("*") if entry.is_file()}


@posix_only
def test_file_origin_without_filter_support_fetches_a_complete_staging_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    home = tmp_path / "home"
    staged = asyncio.run(acquire_into_staging(_file_source(origin), home=home))
    with staged:
        assert _missing_objects(staged.git_dir) == []
        assert staged.object_format == "sha1"
        assert len(staged.default_revision) == 40
        assert staged.default_remote_ref == "refs/remotes/origin/topic"
        assert staged.git_dir.is_dir()
        assert (staged.git_dir / "config").is_file()
        assert staged.source_id == source_identity("file", staged.source.normalized)
        assert any(
            lock.kind is LockKind.STAGING_ENTRY and lock.key == staged.entry
            for lock in held_locks()
        )
        assert list((home / "sources").iterdir()) == []
        assert list((home / "repos").iterdir()) == []
        assert _inodes(staged.git_dir).isdisjoint(_inodes(origin))
        leaked = [
            path
            for path in [staged.git_dir, *staged.git_dir.rglob("*")]
            if path.exists() and path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO)
        ]
        assert leaked == []


@posix_only
def test_a_live_staging_entry_survives_the_startup_sweep_then_abandon_deletes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    home = tmp_path / "home"
    staged = asyncio.run(acquire_into_staging(_file_source(origin), home=home))
    entry = staged.entry
    with staged:
        report = sweep_staging(home)
        assert f"staging/{entry}" in report.live
        assert staged.git_dir.is_dir()
    staging = home / "staging"
    assert list(staging.iterdir()) == []


@posix_only
def test_a_missing_file_origin_abandons_without_leaving_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    missing = tmp_path / "missing.git"
    home = tmp_path / "home"
    with pytest.raises(RemoteUnavailableError):
        asyncio.run(acquire_into_staging(_file_source(missing), home=home))
    staging = home / "staging"
    if staging.is_dir():
        assert list(staging.iterdir()) == []


@posix_only
def test_a_partial_clone_source_is_refused_with_a_typed_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A blobless clone lacks blobs its own upload-pack cannot send."""
    _allow_installed_git(monkeypatch)
    upstream = _origin(tmp_path)
    _git(upstream, "config", "uploadpack.allowFilter", "true")
    partial = tmp_path / "partial.git"
    _git(
        tmp_path,
        "clone",
        "-q",
        "--bare",
        "--filter=blob:none",
        "--",
        f"file://{upstream.resolve()}",
        str(partial),
    )
    # Its promisor is gone, so no Git can fetch the missing blobs, lazy fetch or not.
    shutil.rmtree(upstream)
    home = tmp_path / "home"
    with pytest.raises(PartialCloneSourceError, match="partial clone missing objects"):
        asyncio.run(acquire_source(_file_source(partial), home=home))
    assert list((home / "staging").iterdir()) == []
    assert list((home / "sources").iterdir()) == []
    assert list((home / "repos").iterdir()) == []


@posix_only
def test_a_crashed_staging_holder_is_swept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    home = tmp_path / "home"
    staged = asyncio.run(acquire_into_staging(_file_source(origin), home=home))
    lock = staged._lock
    assert lock is not None
    lock.release()
    staged._lock = None
    report = sweep_staging(home)
    assert f"staging/{staged.entry}" in report.removed
    assert not staged.git_dir.exists()


def test_ssh_sources_are_out_of_scope_for_staging_fetch() -> None:
    source = classify_root_argument("ssh://git@example.com/owner/repo.git")
    assert isinstance(source, GitSource)
    with pytest.raises(AcquisitionError, match="ssh Git sources are not acquired yet"):
        asyncio.run(acquire_into_staging(source, home=Path("/tmp/unused")))


def test_git_below_the_acquisition_floor_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Staging checks the floor itself, whoever calls it.

    ``acquire_source`` refuses a miss before it gets here, so the transcript of a
    below-floor Git, ``cli-cache-unsupported-git.txt``, passes without this check.
    """

    origin = _origin(tmp_path)
    home = tmp_path / "home"

    def refuse() -> tuple[int, int, int]:
        raise UnsupportedGitVersionError("git version 2.39.5", "2.43.7")

    monkeypatch.setattr("metabrowser.cache.acquire.require_acquisition_git", refuse)
    with pytest.raises(UnsupportedGitVersionError):
        asyncio.run(acquire_into_staging(_file_source(origin), home=home))
    assert not (home / "staging").exists() or list((home / "staging").iterdir()) == []


@posix_only
def test_a_cache_hit_does_not_open_the_home_for_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    home = tmp_path / "home"
    source = _file_source(origin)
    first = asyncio.run(acquire_source(source, home=home))

    def refuse_write(home_path: Path | None = None, *, version: str | None = None) -> object:
        raise AssertionError("a cache hit must not open the home for write")

    monkeypatch.setattr(acquire_module, "open_cache", refuse_write)
    second = asyncio.run(acquire_source(source, home=home))
    assert second.store_id == first.store_id
    assert second.slug == first.slug
    assert second.git_dir == first.git_dir


def _occupy_store_key(home: Path, key: str, *, store_id: str) -> None:
    """Publish a store record at *key* that says it is *store_id*, as another store would."""

    ensure_private_directory(home, store_directory(key))
    write_record_atomic(
        home,
        store_record(key, "store.yml"),
        RepositoryStore(
            id=store_id,
            created_at="2026-09-17T12:00:00Z",
            acquisition=StoreAcquisition(git_version="2.50.1", object_format="sha1"),
        ),
        REPOSITORY_STORE_CONTRACT_ID,
    )


@posix_only
def test_a_store_is_named_for_its_repository_and_the_start_of_its_identity_in_base_36(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    source = _file_source(_origin(tmp_path))
    published = asyncio.run(acquire_source(source, home=tmp_path / "home"))

    first = store_key_candidates(source.transport, source.normalized, published.store_id)[0]
    assert published.store_key == first
    assert is_store_key(first)
    assert first.startswith("local-origin-")
    assert len(first.rpartition("-")[2]) == 11
    assert store_key_matches_identity(first, published.store_id)
    assert published.git_dir == published.home / "repos" / first / "repository.git"
    assert published.store_id.removeprefix("sha256:") not in str(published.git_dir)


@posix_only
def test_a_store_never_shares_a_name_another_store_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first-choice name is taken by a different store, so this one takes the next.

    The odds of that are what ``NAME_SUFFIX_CHARS`` sizes; this is what happens
    when they are beaten: nothing is shared, the other store is not touched, and the
    lookup that follows finds this store at the name it took.
    """

    _allow_installed_git(monkeypatch)
    source = _file_source(_origin(tmp_path))
    home = tmp_path / "home"
    store_id = repository_store_id(source_identity(source.transport, source.normalized), "sha1")
    first, second, *_ = store_key_candidates(source.transport, source.normalized, store_id)
    stranger = "sha256:" + "f" * 64
    open_cache(home)
    _occupy_store_key(home, first, store_id=stranger)
    held_before = (home / store_directory(first) / "store.yml").read_bytes()

    published = asyncio.run(acquire_source(source, home=home))

    assert published.store_key == second
    assert published.store_id == store_id
    assert (home / store_directory(first) / "store.yml").read_bytes() == held_before
    assert not (home / store_directory(first) / "repository.git").exists()
    found = cached_source(source, home)
    assert found is not None and found.store_key == second
    again = asyncio.run(acquire_source(source, home=home))
    assert again.store_key == second and not again.fetched

    # The shorter name is free again, and the store is still found where it took its name.
    shutil.rmtree(home / store_directory(first))
    found = cached_source(source, home)
    assert found is not None and found.store_key == second


@posix_only
def test_an_alias_whose_store_is_at_no_key_is_a_miss_and_the_next_open_publishes_the_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clone an older release finishes after the migration is named by its whole digest.

    Its alias names the store, and no key holds it. That used to refuse every open of the
    repository with "the aliased store is missing", with nothing to repair it but editing
    the cache. It is a miss now, as a source with no store is: the open that follows
    fetches the repository again, publishes it under its key beside the old directory,
    and leaves the alias as it is.
    """

    _allow_installed_git(monkeypatch)
    source = _file_source(_origin(tmp_path))
    home = tmp_path / "home"
    first = asyncio.run(acquire_source(source, home=home))
    digest = first.store_id.removeprefix("sha256:")
    stores = home / "repos"
    (stores / first.store_key).rename(stores / digest)
    alias = home / source_record(first.slug, "store-alias.yml")
    alias_before = alias.read_bytes()

    assert cached_source(source, home) is None
    again = asyncio.run(acquire_source(source, home=home))

    assert again.fetched
    assert (again.store_key, again.store_id) == (first.store_key, first.store_id)
    assert (stores / again.store_key / "repository.git").is_dir()
    assert (stores / digest).is_dir(), "the older release's directory is left for its owner"
    assert alias.read_bytes() == alias_before
    found = cached_source(source, home)
    assert found is not None and found.store_key == first.store_key


@posix_only
def test_an_aliased_store_that_lost_its_state_record_is_still_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    source = _file_source(_origin(tmp_path))
    home = tmp_path / "home"
    first = asyncio.run(acquire_source(source, home=home))
    (home / store_record(first.store_key, "state.yml")).unlink()

    with pytest.raises(ValidationFailedError, match="no state.yml"):
        cached_source(source, home)


@posix_only
def test_a_store_directory_that_records_no_store_is_damage_and_not_a_free_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    source = _file_source(_origin(tmp_path))
    home = tmp_path / "home"
    store_id = repository_store_id(source_identity(source.transport, source.normalized), "sha1")
    open_cache(home)
    key = store_key_candidates(source.transport, source.normalized, store_id)[0]
    ensure_private_directory(home, store_directory(key))

    with pytest.raises(StoreDamagedError):
        asyncio.run(acquire_source(source, home=home))


@posix_only
def test_a_future_home_is_refused_before_opening_the_cache_for_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The refusal itself is in ``cli-cache-repair-guidance.txt``; its order is not.

    Opening the cache refuses a future layout too and happens to leave the home as it
    was, so the transcript reads the same whichever check comes first.
    """

    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    home = tmp_path / "home"
    source = _file_source(origin)
    asyncio.run(acquire_source(source, home=home))
    layout = home / "layout.yml"
    layout.write_text(layout.read_text(encoding="utf-8").replace("format: f03", "format: f04", 1))

    def refuse_write(home_path: Path | None = None, *, version: str | None = None) -> object:
        raise AssertionError("a future layout must not open the home for write")

    monkeypatch.setattr(acquire_module, "open_cache", refuse_write)
    with pytest.raises(FutureLayoutFormatError, match="Upgrade Metabrowser"):
        asyncio.run(acquire_source(source, home=home))


@posix_only
def test_a_writable_cache_hit_records_last_opened_at(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    home = tmp_path / "home"
    source = _file_source(origin)
    first = asyncio.run(acquire_source(source, home=home))
    opened = _last_opened_at(home, first.slug)
    assert opened is not None
    second = asyncio.run(acquire_source(source, home=home))
    later = _last_opened_at(home, second.slug)
    assert later is not None
    assert later >= opened


@posix_only
@skip_as_root
def test_a_read_only_hit_keeps_the_published_last_opened_at(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    home = tmp_path / "home"
    source = _file_source(origin)
    first = asyncio.run(acquire_source(source, home=home))
    opened = _last_opened_at(home, first.slug)
    _remove_owner_write(home)
    try:
        second = asyncio.run(acquire_source(source, home=home))
        assert second.store_id == first.store_id
        assert _last_opened_at(home, second.slug) == opened
    finally:
        _restore_owner_write(home)


@posix_only
def test_a_dropped_last_opened_at_write_does_not_fail_the_hit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    home = tmp_path / "home"
    source = _file_source(origin)
    first = asyncio.run(acquire_source(source, home=home))

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(acquire_module, "write_record_atomic", refuse)

    def refuse_write(home_path: Path | None = None, *, version: str | None = None) -> object:
        raise AssertionError("a cache hit must not open the home for write")

    monkeypatch.setattr(acquire_module, "open_cache", refuse_write)
    second = asyncio.run(acquire_source(source, home=home))
    assert second.store_id == first.store_id
    assert second.slug == first.slug


@posix_only
def test_a_contended_alias_lock_does_not_fail_the_hit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_installed_git(monkeypatch)
    origin = _origin(tmp_path)
    home = tmp_path / "home"
    source = _file_source(origin)
    first = asyncio.run(acquire_source(source, home=home))

    def busy(*_args: object, **_kwargs: object) -> object:
        raise LockBusyError(LockKind.SOURCE_ALIAS, first.slug)

    monkeypatch.setattr(acquire_module, "source_alias_lock", busy)
    second = asyncio.run(acquire_source(source, home=home))
    assert second.store_id == first.store_id


@posix_only
def test_staging_writers_inherit_the_entry_lease_and_not_the_reservation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reviews A7, A12, and E7: which descriptors are open in each staging Git process.

    The entry's liveness lock keeps a sweep from removing a killed owner's entry while its
    Git still writes. The source reservation is the owner's alone, so a dead owner's
    orphaned fetch cannot keep other processes' cold opens waiting. A `git` first on the
    way to the real one lists the descriptors open in it, so this sees what reached the
    child, not what a caller passed: dropping `pass_fds` anywhere on the way fails it.
    """
    _allow_installed_git(monkeypatch)
    source = _file_source(_origin(tmp_path))
    real_git = subprocess.run(
        ["sh", "-c", "command -v git"], check=True, capture_output=True, text=True
    ).stdout.strip()
    log = tmp_path / "git-descriptors.log"
    wrapper = tmp_path / "descriptor-git" / "git"
    wrapper.parent.mkdir()
    wrapper.write_text(
        "#!/bin/sh\n"
        f'printf "%s\\t%s\\n" "$*" "$(ls /dev/fd | tr "\\n" " ")" >> "{log}"\n'
        f'exec "{real_git}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    monkeypatch.setattr("metabrowser.git.process.git_executable", lambda: str(wrapper))
    real_claim = acquire_module._open_and_claim_staging  # pyright: ignore[reportPrivateUsage]
    real_reserve = acquire_module._reserve_acquisition  # pyright: ignore[reportPrivateUsage]
    staging: list[int] = []
    reserved: list[int] = []

    def claimed(*args: Any, **kwargs: Any) -> Any:
        claim = real_claim(*args, **kwargs)
        staging.append(claim.lock.descriptor)
        return claim

    async def reserve(*args: Any, **kwargs: Any) -> CacheLock:
        lock = await real_reserve(*args, **kwargs)
        reserved.append(lock.descriptor)
        return lock

    monkeypatch.setattr(acquire_module, "_open_and_claim_staging", claimed)
    monkeypatch.setattr(acquire_module, "_reserve_acquisition", reserve)
    assert asyncio.run(acquire_source(source, home=tmp_path / "home")).fetched
    (entry,) = staging
    (reservation,) = reserved
    runs: list[tuple[str, set[int]]] = []
    for line in log.read_text(encoding="utf-8").splitlines():
        argv, _, listed = line.partition("\t")
        words = argv.split()
        while words and words[0].startswith("-"):
            words = words[2:] if words[0] in {"-c", "-C", "--git-dir"} else words[1:]
        runs.append((words[0] if words else "", {int(fd) for fd in listed.split()}))
    for name in ("init", "config", "fetch"):
        assert any(command == name and entry in fds for command, fds in runs), (name, runs)
    assert all(reservation not in fds for _command, fds in runs), runs
    assert any(command == "ls-remote" and entry not in fds for command, fds in runs), runs


@posix_only
def test_a_cold_open_waits_out_the_owners_worst_case_and_names_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review B4: the wait covers two attempts, and its failure names the lock."""
    from metabrowser.cache.locks import source_acquisition_lock, source_acquisition_lock_name
    from metabrowser.cache.origin import REMOTE_PROBE_TIMEOUT_S
    from metabrowser.git.process import GIT_ACQUISITION_TIMEOUT_S

    assert acquire_module.RESERVATION_WAIT_S >= 2 * (
        GIT_ACQUISITION_TIMEOUT_S + REMOTE_PROBE_TIMEOUT_S
    )
    _allow_installed_git(monkeypatch)
    source = _file_source(_origin(tmp_path))
    home = tmp_path / "home"
    other = tmp_path / "other"
    other.mkdir()
    asyncio.run(acquire_source(_file_source(_origin(other)), home=home))
    source_id = source_identity(source.transport, source.normalized)
    held = source_acquisition_lock(home, source_id)
    monkeypatch.setattr(acquire_module, "RESERVATION_WAIT_S", 0.05)
    notes: list[str] = []
    try:
        with pytest.raises(AcquisitionError) as refused:
            asyncio.run(acquire_source(source, home=home, on_note=notes.append))
    finally:
        held.release()
    assert source_acquisition_lock_name(source_id) in str(refused.value)
    assert len(notes) == 1 and notes[0].startswith("waiting for another Metabrowser process")


@posix_only
def test_a_store_says_when_it_last_fetched_and_falls_back_to_what_it_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    from metabrowser.cache.acquire import store_last_fetch_at

    _allow_installed_git(monkeypatch)
    published = asyncio.run(acquire_source(_file_source(_origin(tmp_path)), home=tmp_path / "home"))
    stamp = store_last_fetch_at(published)
    assert stamp is not None and stamp == published.last_fetch_at
    # A store whose state cannot be read answers with the time it was published with.
    elsewhere = replace(
        published, home=tmp_path / "elsewhere", last_fetch_at="2000-01-01T00:00:00Z"
    )
    assert store_last_fetch_at(elsewhere) == "2000-01-01T00:00:00Z"
