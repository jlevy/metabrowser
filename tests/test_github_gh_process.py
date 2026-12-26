"""What the gh runner launches: one owned child per read, and read-only GraphQL only.

Review A5 removed the in-flight sharing of identical reads, for which a
measurement found nothing to share; the spawn cancellation it brought stays. Review C2
made the GraphQL read-only check read the document's definitions, not its first word.
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any, cast

import pytest

from metabrowser.builtin_plugins.github import (
    gh,
    pull_cores,
    pull_list_refresh,
    pull_timeline,
    pulls,
)

_PATH = "repos/octo/demo/commits/abc/status"


def test_a_cancelled_read_reaps_a_child_still_spawning(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gh, "gh_executable", lambda: sys.executable)
    real_spawn = asyncio.create_subprocess_exec

    async def check() -> None:
        started = asyncio.Event()
        return_child = asyncio.Event()
        children: list[asyncio.subprocess.Process] = []

        async def paused_spawn(*_args: str, **kwargs: Any) -> asyncio.subprocess.Process:
            child = await real_spawn(*_args, **kwargs)
            children.append(child)
            started.set()
            await return_child.wait()
            return child

        monkeypatch.setattr(asyncio, "create_subprocess_exec", paused_spawn)
        reader = asyncio.create_task(
            gh._run(["-c", "import time; time.sleep(60)"], timeout_s=20, max_bytes=1024)
        )
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
            reader.cancel()
            for _ in range(3):
                await asyncio.sleep(0)
            assert not reader.done(), "the read waits for the spawn it interrupted"
        finally:
            return_child.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(reader, timeout=5)
        (child,) = children
        assert child.returncode is not None

    asyncio.run(check())


def _production_queries() -> list[str]:
    listing = pull_list_refresh._QUERY  # pyright: ignore[reportPrivateUsage]
    filters = pull_list_refresh._FILTERS  # pyright: ignore[reportPrivateUsage]
    lists = [
        listing.replace("ORDER", order).replace("FILTER", text)
        for order in ("UPDATED_AT", "CREATED_AT")
        for text in filters.values()
    ]
    cores = [pull_cores._batch_query(count) for count in (1, 2, 25)]  # pyright: ignore[reportPrivateUsage]
    timeline = pull_timeline._QUERY  # pyright: ignore[reportPrivateUsage]
    timeline_cont = pull_timeline._CONTINUATION_QUERY  # pyright: ignore[reportPrivateUsage]
    return [timeline, timeline_cont, pulls._CORE_QUERY, *lists, *cores]  # pyright: ignore[reportPrivateUsage]


def test_every_query_the_plugin_sends_is_admitted() -> None:
    for query in _production_queries():
        assert gh._is_one_read_only_query(query), query  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(
    "document",
    [
        "  query Q { a } mutation M { b }",
        "query Q { a }\n# a comment\nmutation M { b }",
        "{ a } subscription S { b }",
        "queryish { a }",
        "mutation M { a }",
        "query A { a } query B { b }",
        "type Query { a: Int }",
        "query Q { a",
        "query Q { a } }",
        "query Q { a } \x00",
    ],
)
def test_a_document_that_is_not_one_query_is_refused_before_launch(
    monkeypatch: pytest.MonkeyPatch, document: str
) -> None:
    launched: list[object] = []

    async def launch(*args: object, **_kwargs: object) -> object:
        launched.append(args)
        raise AssertionError("a refused document reached gh")

    monkeypatch.setattr(gh, "_run", launch)
    with pytest.raises(ValueError, match="only a fixed GraphQL query"):
        asyncio.run(gh.gh_graphql(document, {}))
    assert launched == []


@pytest.mark.parametrize(
    "document",
    [
        'query Q { a(text: "mutation M { b }") }',
        'query Q { a(text: """ } mutation M { """) }',
        "query Q($n: Int = 3) { ...F } fragment F on Query { a }",
        "﻿{ a }",
    ],
)
def test_strings_comments_and_fragments_do_not_hide_or_add_operations(document: str) -> None:
    assert gh._is_one_read_only_query(document)  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize("name", ["query", "operationName"])
def test_gh_request_fields_are_not_variables(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    async def launch(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("a refused request reached gh")

    monkeypatch.setattr(gh, "_run", launch)
    with pytest.raises(ValueError, match="invalid GraphQL variable name"):
        asyncio.run(gh.gh_graphql("query Q { a }", {name: "M"}))


@pytest.mark.macos_tier
@pytest.mark.skipif(sys.platform != "darwin", reason="Darwin guardian cleanup")
@pytest.mark.parametrize("failure", ["timeout", "cancel"])
def test_guarded_cleanup_with_both_output_pipes_paused(
    failure: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from metabrowser.git import darwin_group

    monkeypatch.setattr(darwin_group, "COMPLETION_TIMEOUT_S", 2.0)
    program = """
import os, threading
def fill(fd):
    block = b'x' * (16 * 1024)
    while True:
        os.write(fd, block)
threading.Thread(target=fill, args=(2,), daemon=True).start()
fill(1)
"""

    async def scenario() -> None:
        streams: list[asyncio.StreamReader] = []
        fail = asyncio.Event()

        both_paused = asyncio.Event()
        original_feed = asyncio.StreamReader.feed_data

        def observe_pause() -> None:
            if len(streams) == 2 and all(cast("Any", stream)._paused for stream in streams):
                both_paused.set()

        def feed(stream: asyncio.StreamReader, data: bytes) -> None:
            original_feed(stream, data)
            observe_pause()

        monkeypatch.setattr(asyncio.StreamReader, "feed_data", feed)

        async def blocked(stream: asyncio.StreamReader, *_: Any, **__: Any) -> Any:
            streams.append(stream)
            observe_pause()
            await fail.wait()
            raise TimeoutError

        monkeypatch.setattr(gh, "_read_capped", blocked)
        asking = asyncio.create_task(
            gh._run_in(sys.executable, ["-c", program], cwd=None, timeout_s=45, max_bytes=1024)
        )
        await asyncio.wait_for(both_paused.wait(), timeout=20)
        if failure == "cancel":
            asking.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asking
        else:
            fail.set()
            with pytest.raises(gh.GhError, match="did not answer"):
                await asking
        assert all(stream.at_eof() for stream in streams)
        assert "not confirmed" not in caplog.text

    asyncio.run(scenario())


def test_gh_account_coalesces_concurrent_calls_and_handles_waiter_cancellation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def scenario() -> None:
        gh.forget_account()
        entered = asyncio.Event()
        release = asyncio.Event()
        calls = 0

        async def fake_api(path: str, *, etag: str | None = None, **_kwargs: Any) -> gh.GhResponse:
            nonlocal calls
            assert path == gh.ACCOUNT_PATH
            calls += 1
            entered.set()
            await release.wait()
            return gh.GhResponse(
                status=200,
                headers={"etag": 'W/"acct-1"'},
                body=b'{"login": "octocat"}',
            )

        monkeypatch.setattr(gh, "gh_api", fake_api)

        # 1. Three concurrent callers share one single-flight `gh api user` call.
        tasks = [asyncio.create_task(gh.gh_account()) for _ in range(3)]
        await asyncio.wait_for(entered.wait(), timeout=5)
        release.set()
        results = await asyncio.wait_for(asyncio.gather(*tasks), timeout=5)
        assert results == ["octocat", "octocat", "octocat"]
        assert calls == 1

        # 2. Cancelling one of two waiters does not abort the shared task for the sibling.
        entered.clear()
        release.clear()
        w1 = asyncio.create_task(gh.gh_account())
        await asyncio.wait_for(entered.wait(), timeout=5)
        w2 = asyncio.create_task(gh.gh_account())
        await asyncio.sleep(0)
        w1.cancel()
        with pytest.raises(asyncio.CancelledError):
            await w1
        release.set()
        assert await asyncio.wait_for(w2, timeout=5) == "octocat"
        assert calls == 2

        # 3. Cancelling the sole waiter cancels and reaps the underlying flight cleanly.
        child_cancelled = False
        sole_entered = asyncio.Event()

        async def hanging_api(*_args: Any, **_kwargs: Any) -> gh.GhResponse:
            nonlocal child_cancelled
            sole_entered.set()
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                child_cancelled = True
                raise
            raise AssertionError("unreachable")

        monkeypatch.setattr(gh, "gh_api", hanging_api)
        sole = asyncio.create_task(gh.gh_account())
        await asyncio.wait_for(sole_entered.wait(), timeout=5)
        sole.cancel()
        with pytest.raises(asyncio.CancelledError):
            await sole
        assert child_cancelled is True

    asyncio.run(scenario())


def test_gh_account_ttl_reuse_invalidation_and_hosts_file_change(
    tmp_path: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import UTC, datetime, timedelta

    from tests.github_pull_fixture import account, install_fake_gh, logged_gh_calls

    config_dir = tmp_path / "gh-config"
    config_dir.mkdir()
    hosts_yml = config_dir / "hosts.yml"
    hosts_yml.write_text("github.com:\n    user: octocat\n", encoding="utf-8")
    monkeypatch.setenv("GH_CONFIG_DIR", str(config_dir))

    env = install_fake_gh(tmp_path, {"auth": account("octocat"), "api": {}})
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    gh.forget_account()

    t0 = datetime(2026, 9, 16, 12, 0, 0, tzinfo=UTC)

    def take_user_calls() -> int:
        # `logged_gh_calls` returns calls recorded since the previous `logged_gh_calls` read.
        return sum(1 for entry in logged_gh_calls(tmp_path) if entry.startswith("gh api user"))

    async def scenario() -> None:
        # 1. Inside reuse_verified_account, repeat calls within TTL reuse the verified login.
        with gh.reuse_verified_account(now=t0):
            assert await gh.gh_account() == "octocat"
            assert await gh.gh_account() == "octocat"
            assert await gh.gh_account() == "octocat"
        assert take_user_calls() == 1

        # 2. Rewriting hosts.yml immediately changes the cache key and forces a fresh check.
        hosts_yml.write_text(
            "github.com:\n    user: octocat\n    git_protocol: https\n", encoding="utf-8"
        )
        with gh.reuse_verified_account(now=t0):
            assert await gh.gh_account() == "octocat"
        assert take_user_calls() == 1

        # 3. Advancing the caller clock past ACCOUNT_VERIFY_TTL_S expires the entry.
        later = t0 + timedelta(seconds=gh.ACCOUNT_VERIFY_TTL_S + 1.0)
        with gh.reuse_verified_account(now=later):
            assert await gh.gh_account() == "octocat"
        assert take_user_calls() == 1

        # 4. force=True and invalidate_account_cache() always bypass the TTL.
        assert await gh.gh_account(force=True, now=later) == "octocat"
        assert take_user_calls() == 1

        gh.invalidate_account_cache()
        with gh.reuse_verified_account(now=later):
            assert await gh.gh_account() == "octocat"
        assert take_user_calls() == 1

        # 5. HTTP 401 in gh_api invalidates cached account verification.
        fake_401 = install_fake_gh(
            tmp_path / "unauth",
            {
                "auth": account("octocat"),
                "api": {
                    "repos/octo/demo/activity": {
                        "status": 401,
                        "headers": {},
                        "body": {"message": "Bad credentials"},
                    }
                },
            },
        )
        saved_env = {k: os.environ.get(k) for k in fake_401}
        for key, value in fake_401.items():
            monkeypatch.setenv(key, value)
        with pytest.raises(gh.GhError) as exc_info:
            await gh.gh_api("repos/octo/demo/activity")
        assert exc_info.value.state == "not_logged_in"

        for key, old in saved_env.items():
            if old is None:
                monkeypatch.delenv(key, raising=False)
            else:
                monkeypatch.setenv(key, old)
        with gh.reuse_verified_account(now=later):
            assert await gh.gh_account() == "octocat"
        assert take_user_calls() == 1

    asyncio.run(scenario())


def test_gh_account_new_caller_during_last_waiter_cancellation_starts_fresh_flight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A1: Evicting a dying flight before cancelling prevents spurious CancelledError."""

    async def scenario() -> None:
        gh.forget_account()
        first_entered = asyncio.Event()
        first_cancelling = asyncio.Event()
        release_teardown = asyncio.Event()
        calls = 0

        async def staged_api(
            path: str, *, etag: str | None = None, **_kwargs: Any
        ) -> gh.GhResponse:
            nonlocal calls
            assert path == gh.ACCOUNT_PATH
            calls += 1
            call_num = calls
            if call_num == 1:
                first_entered.set()
                try:
                    await asyncio.sleep(60)
                except asyncio.CancelledError:
                    first_cancelling.set()
                    await release_teardown.wait()
                    raise
                raise AssertionError("unreachable")
            return gh.GhResponse(
                status=200,
                headers={"etag": 'W/"acct-fresh"'},
                body=b'{"login": "octocat"}',
            )

        monkeypatch.setattr(gh, "gh_api", staged_api)

        w1 = asyncio.create_task(gh.gh_account())
        await asyncio.wait_for(first_entered.wait(), timeout=5)
        w1.cancel()
        await asyncio.wait_for(first_cancelling.wait(), timeout=5)

        # While w1 is suspended awaiting subprocess teardown of flight 1, a new caller
        # arrives with the exact same flight_key and must start flight 2 and succeed.
        w2 = asyncio.create_task(gh.gh_account())
        assert await asyncio.wait_for(w2, timeout=5) == "octocat"
        assert calls == 2

        release_teardown.set()
        with pytest.raises(asyncio.CancelledError):
            await w1

    asyncio.run(scenario())


def test_gh_account_token_env_swap_invalidates_cache_without_storing_raw_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A2: Swapping GH_TOKEN from Token A to Token B invalidates TTL reuse without storing raw tokens."""

    async def scenario() -> None:
        gh.forget_account()
        calls: list[str | None] = []

        async def fake_api(path: str, *, etag: str | None = None, **_kwargs: Any) -> gh.GhResponse:
            assert path == gh.ACCOUNT_PATH
            tok = os.environ.get("GH_TOKEN")
            calls.append(tok)
            login = "alice" if tok == "ghp_secret_token_alpha" else "bob"
            return gh.GhResponse(
                status=200,
                headers={"etag": f'W/"{login}"'},
                body=f'{{"login": "{login}"}}'.encode(),
            )

        monkeypatch.setattr(gh, "gh_api", fake_api)
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        monkeypatch.setenv("GH_TOKEN", "ghp_secret_token_alpha")

        with gh.reuse_verified_account():
            assert await gh.gh_account() == "alice"
            assert await gh.gh_account() == "alice"
            assert calls == ["ghp_secret_token_alpha"]

            # Cache keys must never retain raw token bytes or strings.
            key_repr = repr(list(gh._VERIFIED_ACCOUNTS.keys()))
            assert "ghp_secret_token_alpha" not in key_repr

            # Swap directly from Token A to Token B without unsetting GH_TOKEN.
            monkeypatch.setenv("GH_TOKEN", "ghp_secret_token_beta")
            assert await gh.gh_account() == "bob"
            assert calls == ["ghp_secret_token_alpha", "ghp_secret_token_beta"]
            assert "ghp_secret_token_beta" not in repr(list(gh._VERIFIED_ACCOUNTS.keys()))

    asyncio.run(scenario())
