"""An overlay store: serving a pull request by borrowing a named checkout's objects.

Each test holds one rule of ``plan-2026-11-02-pr-review-mirror-and-checkout.md`` through the
production CLI path, on a replica from ``tests/checkout_replica.py``: never a silently wrong
merge base, refs that are only what the origin sent, a working directory that never lends,
nothing written to the checkout and no Git run in it, the refusals, the sweep, and a checkout
that has gone. Nothing reaches the network: ``remote_url_for`` fetches from a local origin
and a fake ``gh`` answers for the pull request.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from metabrowser.cache import pull_refs
from metabrowser.cache.lender import (
    CheckoutRefusedError,
    Lender,
    LenderRefusal,
    check_lender,
    negotiation_tips,
    own_boundary,
    suggested_checkout,
)
from metabrowser.cache.records import StoreLender
from metabrowser.cache.update import RefreshOutcome, update_store
from metabrowser.git import process as git_process
from metabrowser.git import shallow
from metabrowser.repository_context import discover_repository_context, read_bounded_text
from metabrowser.updates import sources
from tests.checkout_overlay_support import (
    FIFO_SECONDS,
    PULL,
    PULL_ROUTE,
    SOURCE,
    STATUS,
    refused_cat_file,
)
from tests.checkout_overlay_support import linear as linear
from tests.checkout_overlay_support import merge_heavy as merge_heavy
from tests.checkout_overlay_support import pub_changed_paths as _changed_paths
from tests.checkout_overlay_support import pub_common_git_dir as _common_git_dir
from tests.checkout_overlay_support import pub_fifo_at as _fifo_at
from tests.checkout_overlay_support import pub_hostile_configuration as _hostile_configuration
from tests.checkout_overlay_support import pub_names as _names
from tests.checkout_overlay_support import pub_no_deepening as _no_deepening
from tests.checkout_overlay_support import pub_planted as _planted
from tests.checkout_overlay_support import pub_read_only as _read_only
from tests.checkout_overlay_support import pub_Stand as _Stand
from tests.checkout_overlay_support import pub_store_with_dangling_ref as _store_with_dangling_ref
from tests.checkout_overlay_support import pub_within as _within
from tests.checkout_replica import (
    REMOTE_SPELLING,
    clone_checkout,
    fingerprint,
)
from tests.github_pull_fixture import CANONICAL
from tests.golden_harness import (
    ok,
    pinned_git,
    refused,
    run_metab,
)
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="borrowing needs POSIX links and FIFOs"),
]


def test_without_the_certainty_check_the_replica_answers_the_wrong_merge_base(
    merge_heavy: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fixture holds the bug the check is for: with the boundary unread, A1 is served."""

    # Imported above, so that it does not keep the stand-in for the tests after this one.
    assert sources.read_boundary is shallow.read_boundary
    monkeypatch.setattr("metabrowser.git.shallow.read_boundary", lambda _git_dir: frozenset())
    checkout = clone_checkout(
        merge_heavy.replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    envelope = merge_heavy.pull("--checkout", str(checkout))
    assert _names(merge_heavy.replica, envelope["record"]["comparison"]["base"]) == "A1"


def test_a_merge_heavy_depth_3_checkout_is_never_served_the_wrong_merge_base(
    merge_heavy: _Stand,
) -> None:
    replica = merge_heavy.replica
    checkout = clone_checkout(
        replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    envelope = merge_heavy.pull("--checkout", str(checkout))

    # Deepened in the store, within the job: certain at A4, and the true Files changed.
    assert _names(replica, envelope["record"]["comparison"]["base"]) == "A4"
    assert envelope["record"]["unavailable"] == {}
    compared = ok(["api", envelope["comparison_route"], "-C", PULL])
    assert _changed_paths(compared) == {"p"}
    # The link was replaced before Git could write through it.
    assert not (merge_heavy.store / "shallow").is_symlink()


def test_an_uncertain_merge_base_reads_base_uncertain_and_shows_no_files_changed(
    merge_heavy: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    _no_deepening(monkeypatch)
    replica = merge_heavy.replica
    checkout = clone_checkout(
        replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    envelope = merge_heavy.pull("--checkout", str(checkout))
    record = envelope["record"]
    assert record["comparison"] is None
    assert record["unavailable"] == {"comparison": "base_uncertain"}
    assert envelope["comparison_route"] is None
    # The rest of the record stands.
    assert record["pull"]["title"] == "Add p"
    assert replica["A1"] not in json.dumps(record)
    # The boundary is still the checkout's: nothing owned it, since nothing deepened.
    assert (merge_heavy.store / "shallow").is_symlink()


def test_offline_an_uncertain_merge_base_stays_typed_and_no_guess_is_shown(
    merge_heavy: _Stand,
) -> None:
    replica = merge_heavy.replica
    checkout = clone_checkout(
        replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    ok(["fetch", CANONICAL, "--checkout", str(checkout)])
    # The pull request's head is fetched with the origin there, and then the network goes.
    real_fetch = pull_refs.fetch_into_store

    async def offline_once_deepening(
        published: Any,
        specs: list[str],
        *,
        deepen: int | None = None,
        timeout_s: float | None = None,
        exact: Any = None,
    ) -> str | None:
        if deepen is not None:
            raise git_process.GitCommandError(["fetch"], 128, "unable to access")
        return await real_fetch(published, specs, deepen=deepen, timeout_s=timeout_s, exact=exact)

    merge_heavy.monkeypatch.setattr(pull_refs, "fetch_into_store", offline_once_deepening)
    envelope = merge_heavy.pull()
    assert envelope["record"]["comparison"] is None
    assert envelope["record"]["unavailable"] == {"comparison": "base_uncertain"}
    # Read again with nothing to fetch: the same answer, from the record.
    assert merge_heavy.pull()["record"]["unavailable"] == {"comparison": "base_uncertain"}


def test_a_depth_1_checkout_has_an_empty_answer_that_is_uncertain_then_certain(
    merge_heavy: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    replica = merge_heavy.replica
    checkout = clone_checkout(
        replica, merge_heavy.tmp_path / "checkout", "--depth", "1", "--no-single-branch"
    )
    rounds: list[int | None] = []
    real_fetch = pull_refs.fetch_into_store

    async def counted(published: Any, specs: list[str], **kwargs: Any) -> str | None:
        rounds.append(kwargs.get("deepen"))
        return await real_fetch(published, specs, **kwargs)

    monkeypatch.setattr(pull_refs, "fetch_into_store", counted)
    envelope = merge_heavy.pull("--checkout", str(checkout))
    assert _names(replica, envelope["record"]["comparison"]["base"]) == "A4"
    assert [depth for depth in rounds if depth is not None] == list(
        pull_refs.DEEPEN_ROUNDS[: len([depth for depth in rounds if depth is not None])]
    )
    assert any(depth is not None for depth in rounds)
    assert _changed_paths(ok(["api", envelope["comparison_route"], "-C", PULL])) == {"p"}


def test_a_deepened_lender_settles_the_answer_with_no_fetch(
    merge_heavy: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The live boundary: the checkout's own fetch is seen at once, through the link."""

    _no_deepening(monkeypatch)
    replica = merge_heavy.replica
    checkout = clone_checkout(
        replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    assert merge_heavy.pull("--checkout", str(checkout))["record"]["comparison"] is None
    pinned_git(checkout, "remote", "set-url", "origin", replica.url)
    pinned_git(checkout, "fetch", "-q", "--deepen=10", "origin")
    pinned_git(checkout, "remote", "set-url", "origin", REMOTE_SPELLING)
    envelope = ok(["fetch", PULL])
    assert envelope.exit_code == 0
    assert merge_heavy.pull()["record"]["comparison"]["base"] == replica["A4"]
    assert (merge_heavy.store / "shallow").is_symlink()


@pytest.mark.parametrize(
    ("boundary", "certain"),
    [("M2", True), ("M5", False)],
    ids=["below-the-merge-base-is-right", "above-it-is-uncertain"],
)
def test_a_crafted_boundary_cannot_make_a_wrong_answer_certain(
    linear: _Stand, monkeypatch: pytest.MonkeyPatch, boundary: str, certain: bool
) -> None:
    _no_deepening(monkeypatch)
    replica = linear.replica
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    (checkout / ".git" / "shallow").write_text(replica[boundary] + "\n", encoding="utf-8")
    record = linear.pull("--checkout", str(checkout))["record"]
    if certain:
        assert record["comparison"]["base"] == replica["M4"]
    else:
        assert record["comparison"] is None
        assert record["unavailable"] == {"comparison": "base_uncertain"}


def test_an_answer_that_is_a_tip_is_certain_whatever_the_boundary_says(linear: _Stand) -> None:
    """M4 is an ancestor of the head with a boundary beside it: no ancestor can be lower."""

    replica = linear.replica
    side = linear.tmp_path / "side"
    pinned_git(replica.origin, "worktree", "add", "-q", "--detach", str(side), replica["M4"])
    (side / "s").write_text("s\n", encoding="utf-8")
    pinned_git(side, "add", "s")
    pinned_git(side, "commit", "-qm", "S1")
    s1 = pinned_git(side, "rev-parse", "HEAD")
    pinned_git(side, "merge", "-q", "--no-ff", "-m", "merge", replica["H1"])
    tip = pinned_git(side, "rev-parse", "HEAD")
    pinned_git(replica.origin, "update-ref", "refs/heads/side", tip)
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    (checkout / ".git" / "shallow").write_text(s1 + "\n", encoding="utf-8")
    ok(["fetch", CANONICAL, "--checkout", str(checkout)])
    answered = ok(
        [
            "api",
            f"/api/plugin/diff/comparison?left={replica['H1']}&right={tip}&base_policy=merge_base",
            "-C",
            CANONICAL,
        ]
    )
    assert answered.payload()["resolved"]["left"]["id"] == replica["H1"]


def test_the_comparison_route_refuses_an_uncertain_merge_base_too(
    merge_heavy: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Asked for the tips directly, as the page never does, it does not guess either."""

    _no_deepening(monkeypatch)
    replica = merge_heavy.replica
    checkout = clone_checkout(
        replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    merge_heavy.pull("--checkout", str(checkout))
    answered = run_metab(
        [
            "api",
            f"/api/plugin/diff/comparison?left={replica['M7']}&right={replica['H2']}"
            "&base_policy=merge_base",
            "-C",
            PULL,
        ]
    )
    assert answered.exit_code != 0 or "base_uncertain" in answered.stdout
    assert "base_uncertain" in answered.stdout + answered.stderr
    assert replica["A1"] not in answered.stdout


def test_a_named_checkouts_planted_refs_are_never_served(linear: _Stand) -> None:
    replica = linear.replica
    checkout, attacker = _planted(linear)
    served = ok(
        ["api", "/api/source/refs?kind=branch", "-C", CANONICAL, "--checkout", str(checkout)]
    )
    names = {row["name"]: row["commit"] for row in served.payload()["refs"]}
    assert names == {"trunk": replica["M5"]}
    tags = ok(["api", "/api/source/refs?kind=tag", "-C", CANONICAL]).payload()["refs"]
    assert tags == []
    assert linear.store_refs() == {"refs/remotes/origin/trunk": replica["M5"]}
    assert attacker not in linear.store_refs().values()
    # A refresh is the mirror's own fetch, with the same tips, and adds nothing of theirs.
    assert ok(["fetch", PULL]).exit_code == 0
    assert set(linear.store_refs()) == {"refs/remotes/origin/trunk", "refs/pull/1/head"}


def test_tips_are_read_from_files_loose_over_packed_and_only_the_matching_remote(
    tmp_path: Path,
) -> None:
    common = tmp_path / "repo" / ".git"
    (common / "refs" / "remotes" / "upstream" / "feature").mkdir(parents=True)
    (common / "refs" / "remotes" / "origin").mkdir(parents=True)
    a, b, c, d = "a" * 40, "b" * 40, "c" * 40, "d" * 40
    (common / "packed-refs").write_text(
        "# pack-refs with: peeled fully-peeled sorted\n"
        f"{a} refs/remotes/upstream/trunk\n^{d}\n"
        f"{b} refs/remotes/origin/mine\n"
        f"{c} refs/remotes/upstream/old\n",
        encoding="utf-8",
    )
    (common / "refs" / "remotes" / "upstream" / "old").write_text(d + "\n", encoding="utf-8")
    (common / "refs" / "remotes" / "upstream" / "HEAD").write_text(
        "ref: refs/remotes/upstream/trunk\n", encoding="utf-8"
    )
    os.mkfifo(common / "refs" / "remotes" / "upstream" / "feature" / "fifo")
    lender = StoreLender(objects=str(common / "objects"), checkout=str(tmp_path), remote="upstream")
    assert negotiation_tips(lender, preferred="trunk") == (a, d)
    assert negotiation_tips(lender, preferred="old") == (d, a)


def test_a_fork_lends_through_the_remote_that_is_the_repository(linear: _Stand) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "fork")
    pinned_git(checkout, "remote", "rename", "origin", "upstream")
    pinned_git(checkout, "remote", "add", "origin", "https://github.com/forker/demo.git")
    checked = check_lender(checkout, SOURCE)
    assert isinstance(checked, Lender) and checked.remote == "upstream"


def test_the_remote_match_uses_the_providers_grammar_and_ignores_case(linear: _Stand) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "spelled")
    for spelling in (
        "git@github.com:OCTO/Demo.git",
        "ssh://git@github.com/octo/demo",
        "https://user:secret@github.com/octo/demo.git",
    ):
        pinned_git(checkout, "remote", "set-url", "origin", spelling)
        assert isinstance(check_lender(checkout, SOURCE), Lender), spelling


def test_a_fetch_negotiates_from_the_matching_remote_and_only_what_the_store_can_read(
    linear: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fork's own branch is no tip, and one the checkout lost would make Git refuse."""

    replica = linear.replica
    trace = linear.tmp_path / "git-trace"
    real = git_process.git_environment

    def traced(policy: Any = None, **kwargs: Any) -> dict[str, str]:
        return {**real(policy, **kwargs), "GIT_TRACE": str(trace)}

    monkeypatch.setattr(git_process, "git_environment", traced)
    checkout = clone_checkout(replica, linear.tmp_path / "fork")
    pinned_git(checkout, "remote", "rename", "origin", "upstream")
    pinned_git(checkout, "remote", "add", "origin", "https://github.com/forker/demo.git")
    (checkout / "mine").write_text("mine\n", encoding="utf-8")
    pinned_git(checkout, "add", "mine")
    pinned_git(checkout, "commit", "-qm", "the fork's own")
    own = pinned_git(checkout, "rev-parse", "HEAD")
    pinned_git(checkout, "update-ref", "refs/remotes/origin/mine", own)
    lost = "1" * 40
    (checkout / ".git" / "refs" / "remotes" / "upstream" / "lost").write_text(
        lost + "\n", encoding="utf-8"
    )
    # A tip that is no commit, such as a tag of a tree, is no use to Git either.
    blob = pinned_git(checkout, "rev-parse", f"{replica['M1']}:m")
    (checkout / ".git" / "refs" / "remotes" / "upstream" / "blob").write_text(
        blob + "\n", encoding="utf-8"
    )
    ok(["fetch", CANONICAL, "--checkout", str(checkout)])
    fetches = [
        line
        for line in trace.read_text(encoding="utf-8").splitlines()
        if "--negotiation-tip" in line
    ]
    assert fetches
    assert f"--negotiation-tip={replica['M5']}" in fetches[0]
    for absent in (own, lost, blob):
        assert absent not in fetches[0]
    # The store itself is the origin's, whatever the fork holds.
    assert linear.store_refs() == {"refs/remotes/origin/trunk": replica["M5"]}


def test_a_long_list_of_tips_is_cut_and_keeps_the_default_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    common = tmp_path / "repo" / ".git"
    common.mkdir(parents=True)
    main = "f" * 40
    lines = [f"{index:040x} refs/remotes/origin/b{index:05}" for index in range(1, 8)]
    lines.append(f"{main} refs/remotes/origin/zzz-main")
    (common / "packed-refs").write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.setattr("metabrowser.cache.lender.MAX_NEGOTIATION_TIPS", 3)
    lender = StoreLender(objects=str(common / "objects"), checkout=str(tmp_path), remote="origin")
    tips = negotiation_tips(lender, preferred="zzz-main")
    assert len(tips) == 3 and tips[0] == main


def test_a_checkout_of_another_repository_is_refused_and_says_what_it_found(
    linear: _Stand,
) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "other")
    pinned_git(checkout, "remote", "set-url", "origin", "https://user:secret@github.com/a/b.git")
    result = refused(["api", STATUS, "-C", PULL, "--checkout", str(checkout)])
    assert "is not a checkout of https://github.com/octo/demo" in result.error
    assert "origin is https://github.com/a/b" in result.error
    assert "secret" not in result.stderr
    assert not linear.home.exists() or not linear.store.exists()


def test_the_working_directory_never_lends_and_says_so_once(
    linear: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout, _attacker = _planted(linear)
    below = checkout / "deep" / "below"
    below.mkdir(parents=True)
    monkeypatch.chdir(below)

    first = ok(["api", STATUS, "-C", PULL])
    assert first.payload()["borrows"] is None
    assert first.stderr.count("--checkout") == 1
    assert f"--checkout {checkout.resolve()}" in first.stderr
    store = linear.store
    assert not (store / "objects" / "info" / "alternates").exists()
    assert "lender" not in (store.parent / "store.yml").read_text(encoding="utf-8")
    # Only the origin's refs, and a full store: its own objects answer with the checkout gone.
    assert "refs/remotes/origin/release-2.0" not in linear.store_refs()
    second = ok(["api", STATUS, "-C", PULL])
    assert "--checkout" not in second.stderr


def test_a_planted_git_file_pointing_elsewhere_lends_nothing(
    linear: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout, _attacker = _planted(linear)
    stand_here = linear.tmp_path / "planted-file"
    stand_here.mkdir()
    (stand_here / ".git").write_text(f"gitdir: {checkout / '.git'}\n", encoding="utf-8")
    monkeypatch.chdir(stand_here)
    assert ok(["api", STATUS, "-C", CANONICAL]).payload()["borrows"] is None
    assert not (linear.store / "objects" / "info" / "alternates").exists()


def test_no_suggestion_outside_a_checkout_of_the_repository(tmp_path: Path) -> None:
    assert suggested_checkout(SOURCE, tmp_path) is None
    repository = tmp_path / "elsewhere"
    repository.mkdir()
    pinned_git(repository, "init", "-q")
    pinned_git(repository, "remote", "add", "origin", "https://github.com/a/b")
    assert suggested_checkout(SOURCE, repository) is None


def test_a_full_mirror_is_kept_when_a_checkout_is_named_afterwards(linear: _Stand) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    ok(["fetch", CANONICAL])
    named = ok(["api", STATUS, "-C", CANONICAL, "--checkout", str(checkout)])
    assert named.payload()["borrows"] is None
    assert "it is kept" in named.stderr
    assert not (linear.store / "objects" / "info" / "alternates").exists()


def test_a_healthy_overlay_keeps_its_checkout_when_another_is_named(linear: _Stand) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    other = clone_checkout(linear.replica, linear.tmp_path / "other")
    ok(["fetch", CANONICAL, "--checkout", str(checkout)])
    named = ok(["api", STATUS, "-C", CANONICAL, "--checkout", str(other)])
    assert named.payload()["borrows"] == str(checkout.resolve())
    assert "--checkout changed nothing" in named.stderr


def test_checkout_is_refused_on_a_folder(tmp_path: Path) -> None:
    result = refused(["api", STATUS, "-C", str(tmp_path), "--checkout", str(tmp_path)])
    assert "--checkout names a checkout" in result.error


def test_nothing_writes_to_the_checkout_from_acquisition_to_deepening(
    merge_heavy: _Stand,
) -> None:
    replica = merge_heavy.replica
    checkout = clone_checkout(
        replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    before = fingerprint(checkout)
    for name in ("shallow", "config", "packed-refs"):
        assert name in before
    assert any(entry.startswith("objects/") for entry in before)
    restore = _read_only(checkout)
    try:
        before = fingerprint(checkout)
        envelope = merge_heavy.pull("--checkout", str(checkout))
        assert envelope["record"]["comparison"]["base"] == replica["A4"]
        ok(["fetch", PULL])
        ok(["api", envelope["comparison_route"], "-C", PULL])
        ok(["show", "p", "-C", PULL])
        outcome = asyncio.run(
            update_store(merge_heavy.home, merge_heavy.store.parent.name, remote_url=replica.url)
        )
        assert outcome.outcome is RefreshOutcome.succeeded
        assert fingerprint(checkout) == before
    finally:
        restore()


def test_deepening_never_writes_through_the_link_to_the_checkouts_boundary(
    merge_heavy: _Stand,
) -> None:
    """With the link in place Git would replace the checkout's file: own_boundary stops that."""

    replica = merge_heavy.replica
    checkout = clone_checkout(
        replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    boundary = checkout / ".git" / "shallow"
    inode = boundary.stat().st_ino
    text = boundary.read_text(encoding="utf-8")
    merge_heavy.pull("--checkout", str(checkout))
    store_boundary = merge_heavy.store / "shallow"
    assert store_boundary.is_file() and not store_boundary.is_symlink()
    assert store_boundary.read_text(encoding="utf-8") != text
    assert (boundary.stat().st_ino, boundary.read_text(encoding="utf-8")) == (inode, text)
    assert not (checkout / ".git" / "shallow.lock").exists()


def test_own_boundary_removes_a_dangling_link_rather_than_leave_git_to_follow_it(
    tmp_path: Path,
) -> None:
    store = tmp_path / "store"
    store.mkdir()
    (store / "shallow").symlink_to(tmp_path / "gone" / "shallow")
    own_boundary(store)
    assert not os.path.lexists(store / "shallow")


def test_a_boundary_that_cannot_be_copied_stops_the_deepening(tmp_path: Path) -> None:
    store = tmp_path / "store"
    store.mkdir()
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    (store / "shallow").symlink_to(fifo)
    with pytest.raises(OSError, match="could not be copied"):
        own_boundary(store)
    assert (store / "shallow").is_symlink()


def test_a_hostile_checkout_configuration_runs_nothing(merge_heavy: _Stand) -> None:
    replica = merge_heavy.replica
    checkout = clone_checkout(
        replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    marker = merge_heavy.tmp_path / "marker"
    _hostile_configuration(checkout, marker)
    envelope = merge_heavy.pull("--checkout", str(checkout))
    ok(["api", envelope["comparison_route"], "-C", PULL])
    ok(["show", "p", "-C", PULL])
    ok(["fetch", PULL])
    assert not marker.exists(), marker.read_text(encoding="utf-8")


def test_no_git_process_runs_with_the_checkout_as_its_repository(
    merge_heavy: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Git's own trace of every command it runs, children included, never names the checkout."""

    trace = merge_heavy.tmp_path / "git-trace"
    real = git_process.git_environment

    def traced(policy: Any = None, **kwargs: Any) -> dict[str, str]:
        return {**real(policy, **kwargs), "GIT_TRACE": str(trace)}

    monkeypatch.setattr(git_process, "git_environment", traced)
    checkout = clone_checkout(
        merge_heavy.replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    envelope = merge_heavy.pull("--checkout", str(checkout))
    ok(["api", envelope["comparison_route"], "-C", PULL])
    ok(["fetch", PULL])
    lines = trace.read_text(encoding="utf-8").splitlines()
    assert any("fetch" in line for line in lines)
    named = [line for line in lines if "built-in: git" in line or "run_command: " in line]
    assert named
    # Git's trace of a child's argv, and the store's own alternate-refs no-op is ``true``.
    assert not [line for line in named if str(checkout.resolve()) in line and "true" not in line]


@pytest.mark.parametrize(
    ("spoil", "code"),
    [
        (
            lambda c: pinned_git(c, "config", "extensions.partialClone", "origin"),
            "partial_clone",
        ),
        (lambda c: pinned_git(c, "config", "remote.origin.promisor", "true"), "partial_clone"),
        (
            lambda c: (_common_git_dir(c) / "objects" / "pack" / "pack-x.promisor").write_text(""),
            "partial_clone",
        ),
        (
            lambda c: (_common_git_dir(c) / "objects" / "info" / "alternates").write_text(
                "/elsewhere\n"
            ),
            "own_alternates",
        ),
    ],
    ids=["extensions-partialclone", "remote-promisor", "promisor-pack", "own-alternates"],
)
def test_a_lender_that_cannot_lend_falls_to_a_full_clone_and_says_why(
    linear: _Stand, spoil: Callable[[Path], object], code: str
) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    spoil(checkout)
    checked = check_lender(checkout, SOURCE)
    assert isinstance(checked, LenderRefusal) and checked.code == code
    result = ok(["api", STATUS, "-C", PULL, "--checkout", str(checkout)])
    assert result.payload()["borrows"] is None
    assert f"{checked.message}; cloning" in result.stderr
    assert not (linear.store / "objects" / "info" / "alternates").exists()


def test_a_lender_of_another_object_format_falls_to_a_full_clone(linear: _Stand) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    pinned_git(checkout, "config", "extensions.objectFormat", "sha256")
    result = ok(["api", STATUS, "-C", PULL, "--checkout", str(checkout)])
    assert result.payload()["borrows"] is None
    assert "the checkout's objects are sha256 and the origin's are sha1; cloning" in result.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_objects_that_cannot_be_read_fall_to_a_full_clone(linear: _Stand) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    objects = _common_git_dir(checkout) / "objects"
    objects.chmod(0o000)
    try:
        checked = check_lender(checkout, SOURCE)
    finally:
        objects.chmod(0o755)
    assert isinstance(checked, LenderRefusal) and checked.code == "objects_unreadable"


def test_a_path_that_is_no_checkout_is_refused(linear: _Stand) -> None:
    empty = linear.tmp_path / "empty"
    empty.mkdir()
    result = refused(["api", STATUS, "-C", PULL, "--checkout", str(empty)])
    assert "is not a Git checkout" in result.error
    with pytest.raises(CheckoutRefusedError):
        check_lender(linear.tmp_path / "absent", SOURCE)


def test_a_path_holding_a_newline_cannot_be_borrowed_through(linear: _Stand) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "line\nbreak")
    checked = check_lender(checkout, SOURCE)
    assert isinstance(checked, LenderRefusal) and checked.code == "path_not_recordable"


@pytest.mark.parametrize(
    "where",
    ["config", "HEAD", "packed-refs", "shallow", "refs/remotes/origin/trunk", "commondir"],
)
def test_a_fifo_in_the_checkout_blocks_nothing(linear: _Stand, where: str) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    pinned_git(checkout, "pack-refs", "--all")
    _fifo_at(checkout / ".git" / where)

    def discover() -> object:
        try:
            checked = check_lender(checkout, SOURCE)
        except CheckoutRefusedError:
            return None
        if isinstance(checked, Lender):
            negotiation_tips(checked.record)
        return checked

    _within(FIFO_SECONDS, discover)
    _within(FIFO_SECONDS, lambda: discover_repository_context(checkout))
    _within(FIFO_SECONDS, lambda: suggested_checkout(SOURCE, checkout))


def test_a_fifo_boundary_cannot_lend(linear: _Stand) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    _fifo_at(checkout / ".git" / "shallow")
    checked = check_lender(checkout, SOURCE)
    assert isinstance(checked, LenderRefusal) and checked.code == "boundary_unreadable"


def test_a_fifo_is_no_text(tmp_path: Path) -> None:
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    assert _within(FIFO_SECONDS, lambda: read_bounded_text(fifo, 100)) is None


def test_a_linked_worktree_lends_the_common_directorys_objects(linear: _Stand) -> None:
    replica = linear.replica
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    worktree = linear.tmp_path / "feature-x"
    pinned_git(checkout, "worktree", "add", "-q", "-b", "feature-x", str(worktree))
    assert (worktree / ".git").is_file()
    before = fingerprint(checkout)
    status = ok(["api", STATUS, "-C", PULL, "--checkout", str(worktree)]).payload()
    assert status["borrows"] == str(checkout.resolve())
    assert (linear.store / "objects" / "info" / "alternates").read_text(encoding="utf-8") == (
        f"{(checkout / '.git' / 'objects').resolve()}\n"
    )
    assert fingerprint(checkout) == before
    # The linked worktree goes; the common directory and its objects stay.
    pinned_git(checkout, "worktree", "remove", "--force", str(worktree))
    assert ok(["api", STATUS, "-C", PULL]).payload()["borrows"] == str(checkout.resolve())


def test_a_pull_request_reads_the_same_from_an_overlay_as_from_a_full_mirror(
    linear: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    replica = linear.replica
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    ok(["fetch", PULL])
    full_record = linear.pull()["record"]
    route = linear.pull()["comparison_route"]
    full = {
        "comparison": ok(["api", route, "-C", PULL]).stdout,
        "file": ok(["show", "p", "-C", PULL]).stdout,
        "tree": ok(["api", "/api/tree?depth=2", "-C", PULL]).stdout,
    }
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(linear.tmp_path / "overlay-home"))
    overlay_record = ok(["api", PULL_ROUTE, "-C", PULL, "--checkout", str(checkout)]).payload()[
        "record"
    ]
    overlay = {
        "comparison": ok(["api", route, "-C", PULL]).stdout,
        "file": ok(["show", "p", "-C", PULL]).stdout,
        "tree": ok(["api", "/api/tree?depth=2", "-C", PULL]).stdout,
    }
    assert overlay_record == full_record
    assert overlay == full


def test_borrowing_copies_no_object_the_checkout_has(linear: _Stand) -> None:
    replica = linear.replica
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    pinned_git(replica.origin, "update-ref", "refs/keep/fetched", replica["H1"])
    pinned_git(checkout, "remote", "set-url", "origin", replica.url)
    pinned_git(checkout, "fetch", "-q", "origin", "+refs/pull/1/head:refs/remotes/origin/seen")
    pinned_git(checkout, "remote", "set-url", "origin", REMOTE_SPELLING)
    envelope = linear.pull("--checkout", str(checkout))
    assert envelope["record"]["comparison"]["base"] == replica["M4"]
    assert linear.store_git("count-objects") == "0 objects, 0 kilobytes"
    assert linear.store_git("cat-file", "-t", replica["H1"]) == "commit"
    status = ok(["api", STATUS, "-C", PULL])
    assert status.payload()["borrows"] == str(checkout.resolve())
    assert status.payload()["shallow"] is False


def test_a_head_the_checkout_lacks_is_fetched_into_the_store_alone(linear: _Stand) -> None:
    replica = linear.replica
    checkout = clone_checkout(replica, linear.tmp_path / "checkout", "--single-branch")
    before = fingerprint(checkout)
    envelope = linear.pull("--checkout", str(checkout))
    assert envelope["record"]["comparison"]["head"] == replica["H1"]
    assert linear.store_git("cat-file", "-t", replica["H1"]) == "commit"
    assert pinned_git(checkout, "cat-file", "-t", replica["M5"]) == "commit"
    assert fingerprint(checkout) == before
    # What it fetched is its own, and kept as the pack it arrived in: a fetch that
    # unpacked could touch the checkout's objects (``OVERLAY_FETCH_CONFIG``).
    counted = dict(
        line.split(": ", 1) for line in linear.store_git("count-objects", "-v").splitlines()
    )
    assert (counted["count"], counted["packs"]) == ("0", "1")
    assert int(counted["in-pack"]) > 0


def test_the_store_says_what_it_borrows_and_a_full_store_says_nothing(linear: _Stand) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    first = ok(["fetch", CANONICAL, "--checkout", str(checkout)])
    assert f"borrowing objects from {checkout.resolve()}" in first.stderr
    assert f"borrows: {checkout.resolve()}" in first.stdout
    again = ok(["fetch", CANONICAL])
    assert f"borrowing objects from {checkout.resolve()}" in again.stderr
    store = (linear.store.parent / "store.yml").read_text(encoding="utf-8")
    assert "lender:" in store and "remote: origin" in store
    config = linear.store_git("config", "--get", "core.alternateRefsCommand")
    assert config == "true"
    assert linear.store_git("config", "--get", "core.commitGraph") == "false"


def test_a_full_stores_record_has_no_lender_key(linear: _Stand) -> None:
    ok(["fetch", CANONICAL])
    assert "lender" not in (linear.store.parent / "store.yml").read_text(encoding="utf-8")


def test_a_shallow_checkout_says_so(merge_heavy: _Stand) -> None:
    checkout = clone_checkout(
        merge_heavy.replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    result = ok(["api", STATUS, "-C", CANONICAL, "--checkout", str(checkout)])
    assert "history is shallow, as the checkout's is" in result.stderr
    assert result.payload()["shallow"] is True
    assert (merge_heavy.store / "shallow").is_symlink()


def test_the_cache_routes_report_the_mode_and_the_lenders_health(linear: _Stand) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    ok(["fetch", CANONICAL, "--checkout", str(checkout)])
    row = ok(["api", "/api/cache/stores", "-C", CANONICAL]).payload()["stores"][0]
    assert (row["mode"], row["lender"], row["publication"]) == ("overlay", "present", "published")
    assert str(checkout) not in json.dumps(row)
    shutil.move(checkout, linear.tmp_path / "moved")
    row = ok(["api", "/api/cache/stores", "-C", CANONICAL]).payload()["stores"][0]
    assert (row["mode"], row["lender"]) == ("overlay", "lender_missing")


@pytest.mark.parametrize("packed", [False, True], ids=["loose", "packed"])
def test_a_dangling_ref_cannot_wedge_a_refresh(linear: _Stand, packed: bool) -> None:
    _checkout, feat = _store_with_dangling_ref(linear)
    if packed:
        linear.store_git("pack-refs", "--all")
    update = asyncio.run(
        update_store(linear.home, linear.store.parent.name, remote_url=linear.replica.url)
    )
    assert update.outcome is RefreshOutcome.succeeded
    assert "refs/remotes/origin/feat" not in linear.store_refs()
    assert feat not in linear.store_refs().values()


def test_a_pull_requests_dangling_head_cannot_wedge_a_refresh(linear: _Stand) -> None:
    """Pruning cannot heal this one: no refspec of a refresh names ``refs/pull/<n>/head``.

    Git's connectivity check walks every ref, so without the sweep the refresh and its retry
    both die on ``bad object``. The checkout held the pull request's commits, so the store
    holds only the ref, and it dangles once the checkout collects them. Fetching the pull
    request again brings them back.
    """

    replica = linear.replica
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    pinned_git(checkout, "remote", "set-url", "origin", replica.url)
    pinned_git(checkout, "fetch", "-q", "origin", "+refs/pull/1/head:refs/remotes/origin/seen")
    pinned_git(checkout, "remote", "set-url", "origin", REMOTE_SPELLING)
    linear.pull("--checkout", str(checkout))
    assert linear.store_git("count-objects") == "0 objects, 0 kilobytes"
    pinned_git(checkout, "update-ref", "-d", "refs/remotes/origin/seen")
    pinned_git(checkout, "reflog", "expire", "--expire-unreachable=now", "--all")
    pinned_git(checkout, "gc", "-q", "--prune=now")
    assert refused_cat_file(linear.store, replica["H1"])

    update = asyncio.run(
        update_store(linear.home, linear.store.parent.name, remote_url=replica.url)
    )
    assert update.outcome is RefreshOutcome.succeeded
    assert "refs/pull/1/head" not in linear.store_refs()

    assert ok(["fetch", PULL]).exit_code == 0
    assert linear.store_refs()["refs/pull/1/head"] == replica["H1"]
    assert linear.store_git("cat-file", "-t", replica["H1"]) == "commit"


def test_a_branch_the_checkout_lost_comes_back_with_the_refresh(linear: _Stand) -> None:
    """The origin has the branch, and only the objects are gone: a refresh brings them back."""

    replica = linear.replica
    pinned_git(replica.origin, "branch", "-q", "feat", replica["M3"])
    feat_work = linear.tmp_path / "feat"
    pinned_git(replica.origin, "worktree", "add", "-q", str(feat_work), "feat")
    (feat_work / "f").write_text("f\n", encoding="utf-8")
    pinned_git(feat_work, "add", "f")
    pinned_git(feat_work, "commit", "-qm", "F1")
    feat = pinned_git(feat_work, "rev-parse", "HEAD")
    pinned_git(replica.origin, "worktree", "remove", "--force", str(feat_work))
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    ok(["fetch", CANONICAL, "--checkout", str(checkout)])
    assert linear.store_refs()["refs/remotes/origin/feat"] == feat
    pinned_git(checkout, "update-ref", "-d", "refs/remotes/origin/feat")
    pinned_git(checkout, "reflog", "expire", "--expire-unreachable=now", "--all")
    pinned_git(checkout, "gc", "-q", "--prune=now")

    update = asyncio.run(
        update_store(linear.home, linear.store.parent.name, remote_url=replica.url)
    )
    assert update.outcome is RefreshOutcome.succeeded
    assert linear.store_refs()["refs/remotes/origin/feat"] == feat
    assert linear.store_git("cat-file", "-t", feat) == "commit"


def test_a_dangling_ref_cannot_wedge_a_pull_requests_fetch(linear: _Stand) -> None:
    _store_with_dangling_ref(linear)
    envelope = linear.pull()
    assert envelope["record"]["comparison"]["head"] == linear.replica["H1"]
    assert "refs/remotes/origin/feat" not in linear.store_refs()
