"""Split part 2 of ``tests/test_checkout_overlay.py`` for balanced CI sharding."""

from __future__ import annotations

import asyncio
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from metabrowser import server
from metabrowser.builtin_plugins.diff import sidekick
from metabrowser.builtin_plugins.diff.comparison_cache import ComparisonCache
from metabrowser.cache import pull_refs
from metabrowser.cache.acquire import acquire_source
from metabrowser.cache.lender import (
    CheckoutRefusedError,
    Lender,
    check_lender,
    redact_userinfo,
    suggested_checkout,
)
from metabrowser.cache.update import RefreshOutcome, update_store
from metabrowser.capabilities import apply_capabilities
from metabrowser.git.tree_source import GitPath
from tests.checkout_overlay_support import PULL, PULL_ROUTE, SOURCE, STATUS, refused_cat_file
from tests.checkout_overlay_support import linear as linear
from tests.checkout_overlay_support import merge_heavy as merge_heavy
from tests.checkout_overlay_support import merge_heavy_replica as merge_heavy_replica
from tests.checkout_overlay_support import moved as moved
from tests.checkout_overlay_support import pub_COMPARISON as _COMPARISON
from tests.checkout_overlay_support import pub_file_source as _file_source
from tests.checkout_overlay_support import pub_inspect as _inspect
from tests.checkout_overlay_support import pub_lender_missing as _lender_missing
from tests.checkout_overlay_support import pub_no_deepening as _no_deepening
from tests.checkout_overlay_support import (
    pub_no_file_tips_and_unreadable_packs as _no_file_tips_and_unreadable_packs,
)
from tests.checkout_overlay_support import (
    pub_one_loose_object_unreadable as _one_loose_object_unreadable,
)
from tests.checkout_overlay_support import pub_shallow_heavy as _shallow_heavy
from tests.checkout_overlay_support import pub_Stand as _Stand
from tests.checkout_overlay_support import pub_store_objects as _store_objects
from tests.checkout_replica import (
    REMOTE_SPELLING,
    Replica,
    clone_checkout,
)
from tests.github_pull_fixture import CANONICAL
from tests.golden_harness import (
    ok,
    pinned_git,
    refused,
    run_metab,
    serve_published,
    settle,
)
from tests.required_tools import needs_git

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="borrowing needs POSIX links and FIFOs"),
]


def test_a_killed_deepens_lock_is_cleaned_up(merge_heavy: _Stand) -> None:
    replica = merge_heavy.replica
    checkout = clone_checkout(
        replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    merge_heavy.pull("--checkout", str(checkout))
    (merge_heavy.store / "shallow.lock").write_text("", encoding="utf-8")
    ok(["fetch", PULL])
    assert not (merge_heavy.store / "shallow.lock").exists()


@pytest.mark.parametrize(
    "argv",
    [
        ["api", STATUS, "-C", PULL],
        ["api", PULL_ROUTE, "-C", PULL],
        ["show", "m", "-C", PULL],
        ["fetch", PULL],
        ["check", PULL],
    ],
    ids=["status", "pull", "show", "no-serve", "check-api"],
)
def test_a_moved_checkout_is_a_typed_refusal_that_names_the_repair(
    moved: tuple[_Stand, Path, Path], argv: list[str]
) -> None:
    _unused, checkout, _target = moved
    result = refused(argv)
    assert "(lender_missing)" in result.error
    assert str(checkout.resolve()) in result.error
    assert f"metab serve {CANONICAL} --checkout <new path>" in result.error
    assert "Traceback" not in result.stderr


def test_serving_refuses_a_moved_checkout_before_anything_is_bound(
    moved: tuple[_Stand, Path, Path],
) -> None:
    result = refused(["serve", PULL, "--no-open", "--port", "1"])
    assert "(lender_missing)" in result.error


def test_naming_the_new_place_repairs_a_moved_checkout(
    moved: tuple[_Stand, Path, Path],
) -> None:
    stand, checkout, target = moved
    repaired = ok(["api", STATUS, "-C", PULL, "--checkout", str(target)])
    assert repaired.payload()["borrows"] == str(target.resolve())
    assert "borrowing objects from" in repaired.stderr
    # Remembered from then on.
    assert ok(["api", STATUS, "-C", PULL]).payload()["borrows"] == str(target.resolve())
    alternates = (stand.store / "objects" / "info" / "alternates").read_text(encoding="utf-8")
    assert alternates == f"{(target / '.git' / 'objects').resolve()}\n"
    assert os.readlink(stand.store / "shallow") == str((target / ".git" / "shallow").resolve())
    assert not checkout.exists()


def test_a_repair_keeps_a_boundary_the_store_owns_and_gains_the_new_checkouts(
    merge_heavy: _Stand,
) -> None:
    replica = merge_heavy.replica
    checkout = clone_checkout(
        replica, merge_heavy.tmp_path / "checkout", "--depth", "3", "--no-single-branch"
    )
    merge_heavy.pull("--checkout", str(checkout))
    owned = set((merge_heavy.store / "shallow").read_text(encoding="utf-8").split())
    other = clone_checkout(
        replica, merge_heavy.tmp_path / "other", "--depth", "2", "--no-single-branch"
    )
    lent = set((other / ".git" / "shallow").read_text(encoding="utf-8").split())
    shutil.rmtree(checkout)
    ok(["api", STATUS, "-C", PULL, "--checkout", str(other)])
    boundary = merge_heavy.store / "shallow"
    assert not boundary.is_symlink()
    assert set(boundary.read_text(encoding="utf-8").split()) == owned | lent


def test_a_repair_is_checked_as_a_new_lender_is(moved: tuple[_Stand, Path, Path]) -> None:
    stand, _checkout, target = moved
    pinned_git(target, "config", "extensions.partialClone", "origin")
    result = refused(["api", STATUS, "-C", PULL, "--checkout", str(target)])
    assert "cannot repair this mirror" in result.error
    other = stand.tmp_path / "other"
    other.mkdir()
    pinned_git(other, "init", "-q")
    assert "is not a checkout of" in refused(["serve", PULL, "--checkout", str(other)]).error


def test_a_refresh_reports_a_moved_checkout_by_name(moved: tuple[_Stand, Path, Path]) -> None:
    stand, _checkout, _target = moved
    update = asyncio.run(
        update_store(stand.home, stand.store.parent.name, remote_url=stand.replica.url)
    )
    assert update.outcome is RefreshOutcome.lender_missing


def test_a_pull_requests_fetch_reports_a_moved_checkout_by_name(
    moved: tuple[_Stand, Path, Path],
) -> None:
    stand, _checkout, _target = moved
    published = asyncio.run(_inspect(stand))

    async def fetch() -> None:
        await pull_refs.fetch_pull_head(published, 1)

    with pytest.raises(pull_refs.PullRefError) as raised:
        asyncio.run(fetch())
    assert raised.value.state == "lender_missing"


@pytest.mark.parametrize(
    "tamper",
    [
        lambda store, _elsewhere: (store / "objects" / "info" / "alternates").unlink(),
        lambda store, elsewhere: (store / "objects" / "info" / "alternates").write_text(
            f"{elsewhere}\n"
        ),
    ],
    ids=["record-without-alternates", "alternates-naming-elsewhere"],
)
def test_alternates_that_disagree_with_the_record_are_refused_as_damaged(
    linear: _Stand, tamper: Callable[[Path, Path], object]
) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    ok(["fetch", CANONICAL, "--checkout", str(checkout)])
    tamper(linear.store, linear.tmp_path)
    result = refused(["api", STATUS, "-C", CANONICAL])
    assert "(damaged)" in result.error
    for root in (str(linear.tmp_path), CANONICAL):
        row = ok(["api", "/api/cache/stores", "-C", root]).payload()["stores"][0]
        assert row["publication"] == "damaged"
        assert row["problems"][0]["code"] == "mismatch"


def test_alternates_a_full_store_should_not_have_are_refused(linear: _Stand) -> None:
    ok(["fetch", CANONICAL])
    (linear.store / "objects" / "info" / "alternates").write_text(
        f"{linear.tmp_path}\n", encoding="utf-8"
    )
    assert "(damaged)" in refused(["api", STATUS, "-C", CANONICAL]).error


def test_borrowing_cannot_change_the_untrusted_profile(
    linear: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    monkeypatch.setenv("METAB_ACTIVE_CONTENT", "1")
    monkeypatch.setenv("METAB_ALLOW_EDITS", "1")
    refused_edits = refused(
        ["api", STATUS, "-C", PULL, "--checkout", str(checkout), "--allow-edits"]
    )
    assert "always runs under the untrusted profile" in refused_edits.error
    overlay = ok(["api", "/api/capabilities", "-C", PULL, "--checkout", str(checkout)]).payload()
    assert overlay["capabilities"] == {"active_content": False, "mutations": False}
    assert (linear.store / "objects" / "info" / "alternates").exists()
    shutil.rmtree(linear.home)
    full = ok(["api", "/api/capabilities", "-C", PULL]).payload()
    assert full["capabilities"] == overlay["capabilities"]
    assert not (linear.store / "objects" / "info" / "alternates").exists()


def test_a_served_overlay_names_its_checkout_only_where_it_names_its_location(
    linear: _Stand,
) -> None:
    """The path is on the application page, and a mirror's content cannot read it.

    Every answer about the repository's content is free of it. So is the raw form of a
    file, which is what a page of the repository's own could reach, and the status route
    refuses that origin.
    """

    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    ok(["fetch", CANONICAL, "--checkout", str(checkout)])
    path = str(checkout.resolve())
    apply_capabilities(untrusted=True, no_active_content=False, allow_edits=False)
    serve_published(asyncio.run(acquire_source(SOURCE, home=linear.home)))
    with TestClient(server.app) as client:
        assert client.get(STATUS).json()["borrows"] == path
        shell = client.get("/view/")
        assert 'data-mirror-tip="Bare Git mirror that shares objects with a local checkout."' in (
            shell.text
        )
        assert path not in shell.text
        assert "content-security-policy" in shell.headers
        assert client.get("/api/capabilities").json()["capabilities"] == {
            "active_content": False,
            "mutations": False,
        }
        for route in ("/api/tree?depth=2", "/api/catalog", "/api/routes"):
            assert path not in client.get(route).text, route
        refused_origin = client.get(STATUS, headers={"origin": "null"})
        assert refused_origin.status_code == 403
        assert path not in refused_origin.text


def test_a_running_server_answers_by_name_when_the_checkout_goes(linear: _Stand) -> None:
    """Never a traceback or a blank page: a read and a refresh each say what happened."""

    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    ok(["fetch", CANONICAL, "--checkout", str(checkout)])
    apply_capabilities(untrusted=True, no_active_content=False, allow_edits=False)
    serve_published(asyncio.run(acquire_source(SOURCE, home=linear.home)))
    wire = GitPath.from_display("m").to_wire()
    commit = linear.replica["M5"]
    with TestClient(server.app, raise_server_exceptions=False) as client:
        shutil.move(checkout, linear.tmp_path / "moved")
        # A reader already running keeps the packs it has open, so a read may still answer;
        # one that cannot says why, in the shape every route's failure has.
        for route, params in (
            ("/api/file", {"path": wire}),
            ("/api/git/commit/" + commit, {}),
            ("/api/plugin/diff/comparison", {"revision": commit}),
        ):
            answered = client.get(route, params=params)
            assert answered.headers["content-type"].startswith("application/json"), route
            assert answered.status_code == 200 or "error" in answered.json(), route
            assert "Traceback" not in answered.text
            assert str(checkout.resolve()) not in answered.text, route
        started = client.post(
            "/api/source/refresh", json={}, headers={"accept": "application/json"}
        )
        assert started.status_code == 202, started.text
        status = settle(client)
        assert status["last_outcome"]["outcome"] == "lender_missing"


def test_the_source_tip_explains_that_the_mirror_shares_objects(linear: _Stand) -> None:
    from metabrowser.server import (
        _mirror_tip,  # pyright: ignore[reportPrivateUsage]
    )

    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    status = ok(["api", STATUS, "-C", PULL, "--checkout", str(checkout)]).payload()
    tip = _mirror_tip(status)
    assert status["borrows"] == str(checkout.resolve())
    assert tip == "Bare Git mirror that shares objects with a local checkout."


def test_a_boundary_commits_diff_is_refused_on_a_pin_rather_than_shown_against_nothing(
    merge_heavy: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Git grafts a boundary commit into a root, and a root's diff is the whole tree added.

    A5 changes one line of ``f``; its parent A4 is beyond the depth-3 boundary. The
    comparison answers a typed refusal, as ``base_uncertain`` does, never ``+a5``.
    """

    _no_deepening(monkeypatch)
    replica = merge_heavy.replica
    merge_heavy.pull("--checkout", str(_shallow_heavy(merge_heavy)))
    for name in ("A5", "A1"):
        refusal = refused(["api", f"{_COMPARISON}?revision={replica[name]}", "-C", PULL])
        assert "parent_unavailable" in refusal.stdout, name
        assert "+a5" not in refusal.stdout
        detail = ok(["api", f"/api/git/commit/{replica[name]}", "-C", PULL]).payload()
        assert detail["files"] == []
        assert set(detail["stats"].values()) == {None}, name
    # A commit above the boundary compares against its parent as ever.
    above = ok(["api", f"{_COMPARISON}?revision={replica['A6']}", "-C", PULL]).payload()
    assert above["resolved"]["left"]["id"] == replica["A5"]


def test_a_real_root_commit_still_compares_against_the_empty_tree(linear: _Stand) -> None:
    replica = linear.replica
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    linear.pull("--checkout", str(checkout))
    root = ok(["api", f"{_COMPARISON}?revision={replica['M1']}", "-C", PULL]).payload()
    assert root["resolved"]["left"]["kind"] == "empty"
    assert [change["new"]["path"] for change in root["manifest"]["files"]] == ["m"]
    detail = ok(["api", f"/api/git/commit/{replica['M1']}", "-C", PULL]).payload()
    assert detail["stats"]["files_added"] == 1


def test_a_shallow_folder_refuses_a_boundary_commits_diff_the_same_way(
    merge_heavy: _Stand,
) -> None:
    """The same defect on a served checkout, fixed in the one adapter both read through."""

    replica = merge_heavy.replica
    checkout = _shallow_heavy(merge_heavy)
    refusal = refused(["api", f"{_COMPARISON}?revision={replica['A5']}", "-C", str(checkout)])
    assert "parent_unavailable" in refusal.stdout
    assert "+a5" not in refusal.stdout
    at_cli = run_metab(["diff", replica["A5"], "-C", str(checkout)])
    assert at_cli.exit_code != 0 and "parent_unavailable" in at_cli.stderr
    assert "+a5" not in at_cli.stdout
    detail = ok(["api", f"/api/git/commit/{replica['A5']}", "-C", str(checkout)]).payload()
    assert detail["files"] == [] and set(detail["stats"].values()) == {None}
    # The log is Git's cut graph, labelled shallow by the status route; the commit above
    # the boundary and its diff read as ever.
    log = ok(["api", "/api/git/log?limit=10", "-C", str(checkout)]).payload()
    assert [c["parent_ids"] for c in log["commits"] if c["id"] == replica["A5"]] == [[]]
    above = ok(["api", f"{_COMPARISON}?revision={replica['A6']}", "-C", str(checkout)]).payload()
    assert above["resolved"]["left"]["id"] == replica["A5"]


def test_a_refusal_at_the_boundary_is_not_kept_once_the_checkout_deepens(
    merge_heavy: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    _no_deepening(monkeypatch)
    replica = merge_heavy.replica
    checkout = _shallow_heavy(merge_heavy)
    merge_heavy.pull("--checkout", str(checkout))
    own_diff = f"{_COMPARISON}?revision={replica['A5']}"
    from_base = f"{_COMPARISON}?left={replica['M7']}&right={replica['H2']}&base_policy=merge_base"
    assert "parent_unavailable" in refused(["api", own_diff, "-C", PULL]).stdout
    assert "base_uncertain" in refused(["api", from_base, "-C", PULL]).stdout
    pinned_git(checkout, "remote", "set-url", "origin", replica.url)
    pinned_git(checkout, "fetch", "-q", "--unshallow", "origin")
    pinned_git(checkout, "remote", "set-url", "origin", REMOTE_SPELLING)
    for route in (own_diff, from_base):
        assert ok(["api", route, "-C", PULL]).payload()["resolved"]["left"]["id"] == replica["A4"]


def test_a_lenders_own_attributes_change_no_comparison(
    linear: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Git reads the attributes of the repository it runs in, which is the store."""

    replica = linear.replica
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    linear.pull("--checkout", str(checkout))
    route = f"{_COMPARISON}?left={replica['M3']}&right={replica['M5']}"
    before = ok(["api", route, "-C", PULL]).stdout
    (checkout / ".git" / "info").mkdir(exist_ok=True)
    (checkout / ".git" / "info" / "attributes").write_text("* binary\n", encoding="utf-8")
    monkeypatch.setattr(sidekick, "_COMPARISONS", ComparisonCache())
    after = ok(["api", route, "-C", PULL])
    assert after.stdout == before
    assert after.payload()["manifest"]["files"][0]["binary"] is False


def test_a_kept_comparison_is_still_its_commits_diff_when_the_lender_loses_them(
    linear: _Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A kept answer is what any store holding the two commits answers, so it stays.

    One computed after the loss is refused and kept by nobody, and a validator the process
    did not issue is not honored, since the store no longer answers for the commits.
    """

    replica = linear.replica
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    ok(["fetch", CANONICAL, "--checkout", str(checkout)])
    apply_capabilities(untrusted=True, no_active_content=False, allow_edits=False)
    serve_published(asyncio.run(acquire_source(SOURCE, home=linear.home)))
    params = {"left": replica["M3"], "right": replica["M5"]}
    with TestClient(server.app, raise_server_exceptions=False) as client:
        kept = client.get(_COMPARISON, params=params)
        assert kept.status_code == 200
        packs = checkout / ".git" / "objects" / "pack"
        shutil.move(packs, linear.tmp_path / "collected")
        packs.mkdir()
        again = client.get(_COMPARISON, params=params)
        assert (again.status_code, again.content) == (200, kept.content)
        monkeypatch.setattr(sidekick, "_COMPARISONS", ComparisonCache())
        computed = client.get(_COMPARISON, params=params)
        assert computed.status_code == 404 and "unknown revision" in computed.text
        validated = client.get(
            _COMPARISON, params=params, headers={"if-none-match": kept.headers["etag"]}
        )
        assert validated.status_code == 404


def test_a_lender_that_grew_its_own_alternates_is_refused_on_every_later_open(
    linear: _Stand,
) -> None:
    """Git would follow the chain to a directory nothing recorded, on a remembered open too."""

    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    linear.pull("--checkout", str(checkout))
    donor = clone_checkout(linear.replica, linear.tmp_path / "donor")
    chain = checkout / ".git" / "objects" / "info" / "alternates"
    chain.write_text(f"{donor / '.git' / 'objects'}\n", encoding="utf-8")
    for argv in (
        ["api", STATUS, "-C", PULL],
        ["api", PULL_ROUTE, "-C", PULL],
        ["show", "m", "-C", PULL],
        ["fetch", PULL],
    ):
        _lender_missing(refused(argv), "now borrows objects itself")
    # A running server's refresh and a pull request's fetch refuse the same way.
    update = asyncio.run(
        update_store(linear.home, linear.store.parent.name, remote_url=linear.replica.url)
    )
    assert update.outcome is RefreshOutcome.lender_missing
    published = asyncio.run(_inspect(linear))
    with pytest.raises(pull_refs.PullRefError) as raised:
        asyncio.run(pull_refs.fetch_pull_head(published, 1))
    assert raised.value.state == "lender_missing"
    stores = ok(["api", "/api/cache/stores", "-C", CANONICAL]).payload()["stores"]
    assert stores[0]["lender"] == "lender_missing"
    # Naming the same checkout cannot repair it while it borrows; without the chain it lends.
    assert (
        "cannot repair" in refused(["api", STATUS, "-C", PULL, "--checkout", str(checkout)]).error
    )
    chain.unlink()
    assert ok(["api", STATUS, "-C", PULL]).payload()["borrows"] == str(checkout.resolve())


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_an_unreadable_lender_keeps_its_refs_rather_than_being_swept(linear: _Stand) -> None:
    """Every borrowed object reads as missing then; a sweep would delete every ref."""

    replica = linear.replica
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    linear.pull("--checkout", str(checkout))
    before = linear.store_refs()
    assert "refs/remotes/origin/trunk" in before and "refs/pull/1/head" in before
    packs = checkout / ".git" / "objects" / "pack"
    pack_files = sorted(packs.iterdir())
    try:
        # The pack files alone: the directories still read, so only the probe of the
        # checkout's own tips through the store can tell.
        for pack in pack_files:
            pack.chmod(0)
        update = asyncio.run(
            update_store(linear.home, linear.store.parent.name, remote_url=replica.url)
        )
        assert update.outcome is RefreshOutcome.lender_missing
        published = asyncio.run(_inspect(linear))
        with pytest.raises(pull_refs.PullRefError) as raised:
            asyncio.run(pull_refs.fetch_pull_head(published, 1))
        assert raised.value.state == "lender_missing"
        assert linear.store_refs() == before
        # The directory itself unreadable: refused at open as a new lender would be.
        packs.chmod(0)
        _lender_missing(refused(["api", STATUS, "-C", PULL]), "could not be read")
        assert linear.store_refs() == before
    finally:
        packs.chmod(0o755)
        for pack in pack_files:
            pack.chmod(0o644)
    assert ok(["api", STATUS, "-C", PULL]).payload()["borrows"] == str(checkout.resolve())
    assert linear.store_refs() == before


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
@pytest.mark.parametrize(
    "unreadable",
    [_one_loose_object_unreadable, _no_file_tips_and_unreadable_packs],
    ids=["one-loose-object", "no-file-tips"],
)
def test_a_ref_is_swept_only_when_its_object_is_shown_to_be_gone(
    linear: _Stand, unreadable: Callable[[_Stand], tuple[Path, list[Path]]]
) -> None:
    """Review D2: an object the lender holds but cannot lend now is no collected object.

    A permission blip on one loose object, or a lender whose tips no file names, passed the
    probe of the lender's tips, and the sweep deleted a live ref: GitHub keeps every
    ``refs/pull/<n>/head``, and nothing but the next fetch of it brought it back. A ref is
    swept only when its object is in no loose file and every pack of the lender reads.
    """

    checkout, files = unreadable(linear)
    before = linear.store_refs()
    assert "refs/pull/1/head" in before and "refs/remotes/origin/trunk" in before
    try:
        for path in files:
            path.chmod(0)
        update = asyncio.run(
            update_store(linear.home, linear.store.parent.name, remote_url=linear.replica.url)
        )
        assert update.outcome is RefreshOutcome.lender_missing, update
        assert update.swept == ()
        assert linear.store_refs() == before
        published = asyncio.run(_inspect(linear))
        with pytest.raises(pull_refs.PullRefError) as raised:
            asyncio.run(pull_refs.fetch_pull_head(published, 1))
        assert raised.value.state == "lender_missing"
        assert "could not be read" in str(raised.value)
        assert linear.store_refs() == before
    finally:
        for path in files:
            path.chmod(0o444)
    update = asyncio.run(
        update_store(linear.home, linear.store.parent.name, remote_url=linear.replica.url)
    )
    assert update.outcome is RefreshOutcome.succeeded, update
    assert linear.store_refs()["refs/pull/1/head"] == before["refs/pull/1/head"]
    assert checkout.is_dir()


def test_another_repository_at_the_lenders_path_is_refused_and_the_flag_replaces_it(
    linear: _Stand, merge_heavy_replica: Replica
) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    linear.pull("--checkout", str(checkout))
    shutil.rmtree(checkout)
    clone_checkout(merge_heavy_replica, checkout)
    pinned_git(checkout, "remote", "set-url", "origin", "https://github.com/other/repo.git")
    _lender_missing(refused(["api", STATUS, "-C", PULL]), "is not one any more")
    complete = clone_checkout(linear.replica, linear.tmp_path / "complete")
    repaired = ok(["api", STATUS, "-C", PULL, "--checkout", str(complete)])
    assert repaired.payload()["borrows"] == str(complete.resolve())
    assert (
        ok(["api", PULL_ROUTE, "-C", PULL]).payload()["record"]["comparison"]["head"]
        == (linear.replica["H1"])
    )


def test_a_repair_that_stopped_before_its_record_is_finished_by_the_same_command(
    moved: tuple[_Stand, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The alternates file written and the record not: ``--checkout`` finishes it."""

    from metabrowser.cache import acquire

    stand, _checkout, target = moved
    real = acquire.write_record_atomic

    def refusing(*args: Any, **kwargs: Any) -> Any:
        # Only the store's own record, which the repair writes last; the hit's
        # last-opened stamp before it is written as ever.
        if not str(args[1]).endswith("store.yml"):
            return real(*args, **kwargs)
        monkeypatch.setattr(acquire, "write_record_atomic", real)
        raise acquire.AcquisitionError("the disk refused the record")

    monkeypatch.setattr(acquire, "write_record_atomic", refusing)
    stopped = refused(["api", STATUS, "-C", PULL, "--checkout", str(target)])
    assert "Traceback" not in stopped.stderr
    alternates = stand.store / "objects" / "info" / "alternates"
    assert alternates.read_text(encoding="utf-8") == f"{(target / '.git' / 'objects').resolve()}\n"
    # Half written: refused as damaged without the flag, and never a wrong read.
    assert "(damaged)" in refused(["api", STATUS, "-C", PULL]).error
    repaired = ok(["api", STATUS, "-C", PULL, "--checkout", str(target)])
    assert repaired.payload()["borrows"] == str(target.resolve())
    assert ok(["api", STATUS, "-C", PULL]).payload()["borrows"] == str(target.resolve())


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes everything")
@pytest.mark.parametrize(
    ("read_only", "said", "half_written"),
    [
        (
            ("repository.git", "objects", "info"),
            "the mirror could not be repaired: Permission denied",
            False,
        ),
        ((), "cannot be verified as private to the current user", True),
    ],
    ids=["alternates-directory", "record-directory"],
)
def test_a_repair_the_disk_refuses_is_an_error_and_the_same_command_finishes_it(
    moved: tuple[_Stand, Path, Path], read_only: tuple[str, ...], said: str, half_written: bool
) -> None:
    """Review D3: a permission error during a repair printed a traceback.

    Refused at the alternates file, nothing changed and the old refusal stands. Refused at
    the record, after the alternates file and the boundary, the cache's own refusal names
    the storage, and the store is half written and refused as damaged, never read. The
    same command repairs either once the disk allows.
    """

    stand, _checkout, target = moved
    directory = stand.store.parent.joinpath(*read_only)
    alternates = stand.store / "objects" / "info" / "alternates"
    record = stand.store.parent / "store.yml"
    before = (alternates.read_text(encoding="utf-8"), record.read_bytes())
    # Private, as the cache requires of its directories, and not writable.
    directory.chmod(0o500)
    try:
        stopped = refused(["api", STATUS, "-C", PULL, "--checkout", str(target)])
        assert said in stopped.error
        assert "Traceback" not in stopped.stderr
        assert str(stand.home) not in stopped.error
        assert record.read_bytes() == before[1]
        if half_written:
            assert alternates.read_text(encoding="utf-8").startswith(str(target.resolve()))
            assert "(damaged)" in refused(["api", STATUS, "-C", PULL]).error
        else:
            assert alternates.read_text(encoding="utf-8") == before[0]
            _lender_missing(refused(["api", STATUS, "-C", PULL]), "is gone")
    finally:
        directory.chmod(0o700)
    repaired = ok(["api", STATUS, "-C", PULL, "--checkout", str(target)])
    assert repaired.payload()["borrows"] == str(target.resolve())
    assert ok(["api", STATUS, "-C", PULL]).payload()["borrows"] == str(target.resolve())


def test_a_repair_waits_for_no_fetch_and_is_refused_while_one_holds_the_store(
    moved: tuple[_Stand, Path, Path],
) -> None:
    from metabrowser.cache.locks import store_fetch_lock

    stand, _checkout, target = moved
    with store_fetch_lock(stand.home, stand.store.parent.name):
        result = refused(["api", STATUS, "-C", PULL, "--checkout", str(target)])
    assert "Traceback" not in result.stderr
    record = (stand.store.parent / "store.yml").read_text(encoding="utf-8")
    assert str(target.resolve()) not in record
    assert ok(["api", STATUS, "-C", PULL, "--checkout", str(target)]).payload()["borrows"] == str(
        target.resolve()
    )


def test_a_cache_route_says_that_checkout_is_not_applied(moved: tuple[_Stand, Path, Path]) -> None:
    _stand, _checkout, target = moved
    answered = ok(["api", "/api/cache/stores", "-C", PULL, "--checkout", str(target)])
    assert "not applied to a cache route" in answered.stderr
    assert answered.payload()["stores"][0]["lender"] == "lender_missing"
    assert "lender_missing" in refused(["api", STATUS, "-C", PULL]).error


@pytest.mark.parametrize("store", ["full", "overlay"], ids=["full-mirror", "healthy-overlay"])
def test_a_path_that_is_no_checkout_is_refused_the_same_way_on_every_hit(
    linear: _Stand, store: str
) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "checkout")
    ok(["fetch", CANONICAL, *(("--checkout", str(checkout)) if store == "overlay" else ())])
    absent = linear.tmp_path / "absent"
    assert "is not a Git checkout" in refused(["fetch", PULL, "--checkout", str(absent)]).error
    empty = linear.tmp_path / "empty"
    empty.mkdir()
    pinned_git(empty, "init", "-q")
    assert "is not a checkout of" in refused(["fetch", PULL, "--checkout", str(empty)]).error


@pytest.mark.parametrize(
    "spelling",
    [
        "ssh://git:GHP_SUPERSECRET_TOKEN@github.com/a/b.git",
        "GHP_SUPERSECRET_TOKEN@example.com:a/b.git",
        "https://GHP_SUPERSECRET_TOKEN@github.com/a/b.git",
        "git://GHP_SUPERSECRET_TOKEN:x@example.com/a/b.git",
        # A raw ``@`` in the userinfo: everything to the last one before the host goes.
        "https://me@example.com:GHP_SUPERSECRET_TOKEN@example.org/a/b.git",
    ],
    ids=["ssh-password", "scp-user", "https-user", "git-userinfo", "https-at-user"],
)
def test_a_refusal_never_prints_a_remotes_credentials(linear: _Stand, spelling: str) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "other")
    pinned_git(checkout, "remote", "set-url", "origin", spelling)
    result = refused(["api", STATUS, "-C", PULL, "--checkout", str(checkout)])
    assert "is not a checkout of https://github.com/octo/demo" in result.error
    assert "GHP_SUPERSECRET_TOKEN" not in result.stderr + result.stdout
    assert "a/b" in result.error


@pytest.mark.parametrize(
    ("spelled", "shown"),
    [
        ("https://user:token@example.org/a/b.git", "https://example.org/a/b.git"),
        ("user:token@example.com:a/b.git", "example.com:a/b.git"),
        # Review C1 on #740: the userinfo runs to the last ``@`` before the host, through
        # any ``@``, ``?``, or ``#`` a token holds raw.
        ("https://me@example.com:token@example.org/a/b.git", "https://example.org/a/b.git"),
        ("http://user:pa?ss@example.org/a/b.git", "http://example.org/a/b.git"),
        ("git://user:s3cr#t@example.org/a/b.git", "git://example.org/a/b.git"),
        ("me@token@example.com:a/b.git", "example.com:a/b.git"),
        # An ``@`` past the host is the path's or the query's, and stays.
        ("example.com:a@b/c.git", "example.com:a@b/c.git"),
        ("git@example.com:a@b/c.git", "example.com:a@b/c.git"),
        ("http://example.org/a.git?u=a@b", "http://example.org/a.git?u=a@b"),
    ],
)
def test_a_remotes_userinfo_is_removed_to_the_last_at_before_its_host(
    spelled: str, shown: str
) -> None:
    assert redact_userinfo(spelled) == shown


def test_an_ssh_spelling_keeps_its_user_for_the_match(linear: _Stand) -> None:
    checkout = clone_checkout(linear.replica, linear.tmp_path / "spelled")
    pinned_git(checkout, "remote", "set-url", "origin", "ssh://git:token@github.com/octo/demo")
    assert isinstance(check_lender(checkout, SOURCE), Lender)


@pytest.mark.parametrize("relative", [False, True], ids=["absolute", "relative"])
def test_a_remote_spelled_as_a_path_is_the_file_source_of_that_path(
    linear: _Stand, relative: bool
) -> None:
    """``git clone /x/origin.git`` records that spelling, and the documented commands work."""

    replica = linear.replica
    source = _file_source(replica)
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    spelled = os.path.relpath(replica.origin, checkout) if relative else str(replica.origin)
    pinned_git(checkout, "remote", "set-url", "origin", spelled)
    checked = check_lender(checkout, source)
    assert isinstance(checked, Lender) and checked.remote == "origin"
    (checkout / "sub").mkdir()
    assert suggested_checkout(source, checkout / "sub") == checkout.resolve()
    borrowed = ok(["api", STATUS, "-C", source.normalized, "--checkout", str(checkout)])
    assert borrowed.payload()["borrows"] == str(checkout.resolve())
    assert "borrowing objects from" in borrowed.stderr


def test_a_path_remote_matches_only_the_directory_it_names(linear: _Stand) -> None:
    """A lookalike beside the origin, and a path for an https source, lend nothing."""

    replica = linear.replica
    source = _file_source(replica)
    lookalike = replica.origin.parent / "origin.git-not"
    shutil.copytree(replica.origin, lookalike)
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    pinned_git(checkout, "remote", "set-url", "origin", str(lookalike))
    with pytest.raises(CheckoutRefusedError) as refusal:
        check_lender(checkout, source)
    assert f"origin is file://{lookalike}" in str(refusal.value)
    assert suggested_checkout(source, checkout) is None
    # A path never names a GitHub repository, whatever it is called.
    pinned_git(checkout, "remote", "set-url", "origin", str(replica.origin))
    with pytest.raises(CheckoutRefusedError):
        check_lender(checkout, SOURCE)
    assert suggested_checkout(SOURCE, checkout) is None


def test_a_refresh_brings_only_what_the_store_lacks_and_not_the_gap_again(
    linear: _Stand,
) -> None:
    """Review A's measurement: a branch the checkout never fetched, moved by one commit.

    With the lender's tips alone as ``--negotiation-tip``, Git offered none of the store's
    own refs, and the origin sent the branch's whole history again on every refresh. The
    store's refs are tips too now, so a refresh costs the one commit. The store keeps each
    fetch as a pack (``transfer.unpackLimit=1``) so the objects received can be counted.
    """

    replica = linear.replica
    side_work = linear.tmp_path / "side"
    pinned_git(replica.origin, "branch", "-q", "side", replica["M3"])
    pinned_git(replica.origin, "worktree", "add", "-q", str(side_work), "side")
    for number in range(24):
        (side_work / "s").write_text(f"s{number}\n", encoding="utf-8")
        pinned_git(side_work, "add", "s")
        pinned_git(side_work, "commit", "-qm", f"S{number}")
    checkout = clone_checkout(replica, linear.tmp_path / "checkout", "--single-branch")
    ok(["fetch", CANONICAL, "--checkout", str(checkout)])
    assert "refs/remotes/origin/side" in linear.store_refs()
    linear.store_git("config", "transfer.unpackLimit", "1")
    received: list[int] = []
    for number in range(2):
        (side_work / "s").write_text(f"pushed {number}\n" * 2000, encoding="utf-8")
        pinned_git(side_work, "add", "s")
        pinned_git(side_work, "commit", "-qm", f"P{number}")
        before = _store_objects(linear)
        update = asyncio.run(
            update_store(linear.home, linear.store.parent.name, remote_url=replica.url)
        )
        assert update.outcome is RefreshOutcome.succeeded
        received.append(_store_objects(linear) - before)
    # One commit, its tree, and its blob; the 24 commits' 72 objects never again.
    assert received == [3, 3], received


def test_a_swept_pull_head_is_unobserved_and_never_reported_as_gone_from_the_origin(
    linear: _Stand,
) -> None:
    """GitHub keeps every ``refs/pull/<n>/head``; the store removed it, not the origin."""

    replica = linear.replica
    checkout = clone_checkout(replica, linear.tmp_path / "checkout")
    pinned_git(checkout, "remote", "set-url", "origin", replica.url)
    pinned_git(checkout, "fetch", "-q", "origin", "+refs/pull/1/head:refs/remotes/origin/seen")
    pinned_git(checkout, "remote", "set-url", "origin", REMOTE_SPELLING)
    linear.pull("--checkout", str(checkout))
    published = asyncio.run(_inspect(linear))
    pinned_git(checkout, "update-ref", "-d", "refs/remotes/origin/seen")
    pinned_git(checkout, "reflog", "expire", "--expire-unreachable=now", "--all")
    pinned_git(checkout, "gc", "-q", "--prune=now")
    assert refused_cat_file(linear.store, replica["H1"])

    from metabrowser import mirror_refresh
    from metabrowser.cache.repository_store import open_revision
    from metabrowser.cache.served_mirror import StoreMirror
    from metabrowser.git.tree_source import GitRevisionSubject
    from metabrowser.source import reset_source_session, serve_subject_opener

    async def opener() -> GitRevisionSubject:
        return await open_revision(
            home=published.home,
            store_key=published.store_key,
            commit_oid=replica["M5"],
            store_identity=published.store_id,
            ref="refs/pull/1/head",
        )

    apply_capabilities(untrusted=True, no_active_content=False, allow_edits=False)
    reset_source_session()
    serve_subject_opener(opener)
    mirror_refresh.serve_mirror(StoreMirror.from_published(published), pull_request=1)
    with TestClient(server.app, raise_server_exceptions=False) as client:
        started = client.post(
            "/api/source/refresh", json={}, headers={"accept": "application/json"}
        )
        assert started.status_code == 202, started.text
        status = settle(client)
        assert status["last_outcome"]["outcome"] == "succeeded"
        assert "refs/pull/1/head" not in linear.store_refs()
        assert status["ref_on_origin"] is None and status["latest"] is None
