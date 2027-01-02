"""The structured event log: spans, their records, bounds, and the work a page waits on.

The owner asked, 2026-11-19, whether a pull request's Diff summary that does not load
"after many seconds" is captured in the logs. It was not: the refresh and comparison
jobs the page waits on are not requests, and a ``gh`` that timed out left nothing even
at debug level. These tests hold the log to recording that work: a job that starts and
never ends, and a ``gh`` that never answers, each leave a record within seconds.
"""

from __future__ import annotations

import asyncio
import errno
import json
import logging
import os
import stat
import sys
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.testclient import TestClient

from metabrowser import event_log, home
from metabrowser.builtin_plugins.diff.comparison_cache import ComparisonCache
from metabrowser.builtin_plugins.github import gh as gh_module
from metabrowser.builtin_plugins.github import pull_list
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from metabrowser.event_log_route import QueryError, parse_query, read_log
from metabrowser.git.process import GitCommandError, run_git
from metabrowser.mirror_refresh import RefreshCoordinator
from metabrowser.server import _end_request_span, _SlowRequestLogMiddleware
from metabrowser.server_timing import Record
from tests.required_tools import require_git


def _state(tmp_path: Path) -> tuple[Path, Path]:
    state = tmp_path / "state"
    home.ensure_storage_root(state)
    home.ensure_private_directory(state, event_log.EVENTS_DIRECTORY)
    return state, state / event_log.EVENTS_DIRECTORY


@pytest.fixture
def sink(tmp_path: Path) -> Generator[event_log.EventLog]:
    state, directory = _state(tmp_path)
    log = event_log.EventLog(directory, state)
    with event_log.installed(log):
        yield log
    log.close()


def _records(log: event_log.EventLog) -> list[dict[str, Any]]:
    assert log.path is not None
    return [json.loads(line) for line in log.path.read_text(encoding="utf-8").splitlines()]


def _named(log: event_log.EventLog, name: str) -> list[dict[str, Any]]:
    return [record for record in _records(log) if record["name"] == name]


# ── spans and records ─────────────────────────────────────────


def test_no_log_costs_a_shared_span_and_passes_a_job_through() -> None:
    assert not event_log.enabled()
    assert event_log.begin("request", "GET /") is event_log.NULL_SPAN

    async def work() -> int:
        return 7

    coroutine = work()
    assert event_log.job(coroutine, "work") is coroutine
    assert asyncio.run(coroutine) == 7


def test_an_end_record_carries_the_schema_duration_outcome_and_parent(
    sink: event_log.EventLog,
) -> None:
    with event_log.span("request", "GET /api/tree") as outer:
        with event_log.span("subprocess", "git rev-parse", attrs={"args": ["rev-parse"]}):
            pass
        outer.set(status=200)
    inner, request = _records(sink)
    assert inner["v"] == event_log.SCHEMA_VERSION == 1
    assert inner["event"] == "end"
    assert inner["kind"] == "subprocess"
    assert inner["parent"] == request["span"]
    assert inner["outcome"] == "ok"
    assert inner["pid"] == os.getpid()
    assert inner["ts"].endswith("Z")
    assert inner["attrs"] == {"args": ["rev-parse"]}
    assert "parent" not in request
    assert request["attrs"] == {"status": 200}
    assert isinstance(request["dur_ms"], float)


@pytest.mark.parametrize(
    ("raised", "outcome"),
    [
        (asyncio.CancelledError(), "cancelled"),
        (TimeoutError("late"), "timeout"),
        (RuntimeError("broke"), "failed"),
    ],
)
def test_an_exception_ends_the_span_by_its_kind_and_still_propagates(
    sink: event_log.EventLog, raised: BaseException, outcome: str
) -> None:
    with pytest.raises(type(raised)), event_log.span("job", "work"):
        raise raised
    (record,) = _records(sink)
    assert record["outcome"] == outcome
    if outcome != "cancelled":
        assert record["attrs"]["error"].startswith(type(raised).__name__)


def test_a_job_writes_its_start_names_its_parent_and_fails_by_what_it_noted(
    sink: event_log.EventLog,
) -> None:
    async def refresh() -> None:
        event_log.current().note_failure("network_error", "gh did not answer within 15 s")

    async def scenario() -> None:
        with event_log.span("request", "POST /api/plugin/github/pull-refresh"):
            task = asyncio.create_task(event_log.job(refresh(), "pulls.refresh"))
        await task

    asyncio.run(scenario())
    # The start is written when the job first runs, here after its request has ended.
    request, start, end = _records(sink)
    assert (start["event"], start["name"]) == ("start", "pulls.refresh")
    assert start["parent"] == request["span"] == end["parent"]
    assert end["outcome"] == "failed"
    assert end["attrs"] == {
        "failure": "network_error",
        "failure_message": "gh did not answer within 15 s",
    }


# ── work that never finishes ──────────────────────────────────


def test_open_records_mark_a_late_span_at_the_threshold_and_each_doubling(
    sink: event_log.EventLog,
) -> None:
    late = event_log.begin("job", "stuck", announce=True)
    threshold_s = event_log.OPEN_AFTER_MS / 1000
    for after in (0.5, threshold_s + 0.1, threshold_s + 0.2, 2 * threshold_s + 0.1):
        sink.check_open(now=late.started + after)
    opens = [r for r in _named(sink, "stuck") if r["event"] == "open"]
    assert [round(r["dur_ms"] / 1000, 1) for r in opens] == [
        round(threshold_s + 0.1, 1),
        round(2 * threshold_s + 0.1, 1),
    ]
    sink.close()
    assert _named(sink, "stuck")[-1]["outcome"] == "abandoned"
    assert _records(sink)[-1]["name"] == "server.stop"


def test_a_refresh_job_that_never_ends_is_on_record_from_its_start(
    sink: event_log.EventLog,
) -> None:
    """The refresh a pull request page polls for: started, late, then abandoned."""

    async def scenario() -> None:
        coordinator = RefreshCoordinator()
        never = asyncio.Event()

        async def _pull_job() -> None:
            await never.wait()

        with event_log.span("request", "POST /api/plugin/github/pull-refresh"):
            assert coordinator.start("octo/demo:pull/7", _pull_job, network=True) == "started"
        await asyncio.sleep(0)
        (job,) = [s for s in event_log.open_spans() if s.kind == "job"]
        assert job.name == "test_event_log._pull_job"
        sink.check_open(now=sink._open[job.span].started + 3.0)
        await coordinator.aclose()

    asyncio.run(scenario())
    records = _named(sink, "test_event_log._pull_job")
    assert [r["event"] for r in records] == ["start", "open", "end"]
    assert records[0]["attrs"] == {"key": "octo/demo:pull/7", "network": True}
    assert records[1]["dur_ms"] >= event_log.OPEN_AFTER_MS
    assert records[2]["outcome"] == "cancelled"
    assert "queued_ms" in records[2]["attrs"]


def test_the_comparison_a_diff_summary_waits_for_is_a_job_its_request_started(
    sink: event_log.EventLog,
) -> None:
    async def scenario() -> None:
        cache = ComparisonCache()
        never = asyncio.Event()

        async def compute() -> Any:
            await never.wait()

        with event_log.span("request", "GET /api/plugin/github/pull-comparison"):
            waiting = asyncio.create_task(cache.manifest(("store", "left", "right"), compute))
            await asyncio.sleep(0.01)
        (job,) = [s for s in event_log.open_spans() if s.kind == "job"]
        assert job.name == "comparison_cache.manifest"
        waiting.cancel()
        await asyncio.sleep(0)
        # The reader left; the listing it started is still running, and still open.
        assert [s.name for s in event_log.open_spans()] == ["comparison_cache.manifest"]
        for task in asyncio.all_tasks() - {asyncio.current_task()}:
            task.cancel()
        await asyncio.sleep(0.01)

    asyncio.run(scenario())
    start, request, end = (
        _named(sink, "comparison_cache.manifest")[0],
        *(r for r in _records(sink) if r["kind"] == "request"),
        _named(sink, "comparison_cache.manifest")[-1],
    )
    assert start["event"] == "start"
    assert start["parent"] == request["span"]
    assert start["attrs"] == {"key": "store left right"}
    assert request["outcome"] == "ok"
    assert end["outcome"] == "cancelled"


@pytest.mark.skipif(os.name != "posix", reason="the stand-in gh is a POSIX shell script")
def test_a_gh_that_never_answers_ends_timeout_with_where_it_stalled(
    sink: event_log.EventLog, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Step 1 failure: ``gh auth status`` hangs and the refresh says it timed out."""

    directory = tmp_path / "bin"
    directory.mkdir()
    gh = directory / "gh"
    gh.write_text("#!/bin/sh\necho 'connecting to api.github.com' >&2\nexec sleep 30\n")
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{directory}{os.pathsep}{os.environ.get('PATH', '')}")

    # First execution of a newly written script in tmp_path on macOS incurs a
    # post-spawn kernel/security scan (~343-375 ms idle vs ~5.5-6.0 ms on reuse,
    # measured 2026-12-23) inside `_finish`'s `timeout_s`, so 0.5 s races under
    # parallel test load on Darwin.
    timeout_s = 2.0 if sys.platform == "darwin" else 0.5

    async def scenario() -> None:
        async def refresh() -> None:
            with pytest.raises(gh_module.GhError, match=f"did not answer within {timeout_s:g} s"):
                await gh_module.gh_active_account(timeout_s=timeout_s)

        await event_log.job(refresh(), "pulls.refresh")

    asyncio.run(scenario())
    (gh_end,) = _named(sink, "gh auth")
    job_start = _named(sink, "pulls.refresh")[0]
    assert gh_end["outcome"] == "timeout"
    assert gh_end["parent"] == job_start["span"]
    assert gh_end["attrs"]["args"] == [
        "auth",
        "status",
        "--active",
        "--hostname",
        "github.com",
        "--json",
        "hosts",
    ]
    assert gh_end["attrs"]["stalled"] == "before any answer"
    assert gh_end["attrs"]["stderr_tail"] == "connecting to api.github.com"
    assert gh_end["attrs"]["timeout_s"] == timeout_s


def test_git_processes_are_spans_with_their_command_and_failure(
    sink: event_log.EventLog, tmp_path: Path
) -> None:
    require_git()
    repository = tmp_path / "repo"
    repository.mkdir()

    async def scenario() -> None:
        with pytest.raises(GitCommandError):
            await run_git(["rev-parse", "--verify", "no-such-ref"], cwd=repository)

    asyncio.run(scenario())
    (record,) = _named(sink, "git rev-parse")
    assert record["outcome"] == "failed"
    assert record["attrs"]["args"] == ["rev-parse", "--verify", "no-such-ref"]
    assert record["attrs"]["exit"] != 0
    assert "not a git repository" in record["attrs"]["stderr_tail"]


# ── requests ──────────────────────────────────────────────────


def test_every_request_is_a_span_and_a_job_it_starts_names_it(
    sink: event_log.EventLog,
) -> None:
    async def started(_request: Request) -> Response:
        coordinator = RefreshCoordinator()

        async def _files_job() -> None:
            return None

        coordinator.start("octo/demo:pull/7/files", _files_job, network=False)
        await coordinator.drain(timeout_s=5)
        return JSONResponse({"refresh": "started"}, status_code=202)

    async def broken(_request: Request) -> Response:
        return Response("no", status_code=503)

    app = Starlette(
        routes=[Route("/start", started), Route("/broken", broken)],
        middleware=[Middleware(_SlowRequestLogMiddleware, threshold_ms=0, verbose=False)],
    )
    client = TestClient(app)
    assert client.get("/start?number=7").status_code == 202
    assert client.get("/broken").status_code == 503
    (request,) = _named(sink, "GET /start")
    assert request["outcome"] == "ok"
    assert request["attrs"]["status"] == 202
    assert request["attrs"]["query"] == "number=7"
    job_start, job_end = _named(sink, "test_event_log._files_job")
    assert job_start["parent"] == request["span"]
    assert job_end["outcome"] == "ok"
    (failed,) = _named(sink, "GET /broken")
    assert failed["outcome"] == "failed"
    assert failed["attrs"]["status"] == 503


# ── privacy and bounds ────────────────────────────────────────


def test_redaction_drops_tokens_credentials_and_escape_codes() -> None:
    text = (
        "\x1b[31mfatal\x1b[0m: https://x-access-token:secret@github.com/o/r "
        "token ghp_" + "a" * 36 + " Authorization: Bearer abc\x07"
    )
    cleaned = event_log.redact(text)
    assert "secret" not in cleaned
    assert "ghp_" not in cleaned
    assert "abc" not in cleaned
    assert "\x1b" not in cleaned and "\x07" not in cleaned
    assert cleaned.startswith("fatal: https://[credentials]@github.com/o/r")
    assert len(event_log.redact("x" * 5000)) == event_log.MAX_TEXT_CHARS
    # A raw ``@`` in the userinfo: everything to the last one before the host goes.
    cleaned = event_log.redact("fatal: https://me@example.com:secret@github.com/o/r failed")
    assert cleaned == "fatal: https://[credentials]@github.com/o/r failed"


@pytest.mark.parametrize(
    "text",
    [
        "access_token=s3cr3tvalue",
        "client_secret=s3cr3tvalue",
        "GITHUB_TOKEN=s3cr3tvalue",
        "x_api_key: s3cr3tvalue",
        "x-api-key: s3cr3tvalue",
        "password=s3cr3tvalue",
    ],
)
def test_redaction_drops_the_values_of_compound_secret_names(text: str) -> None:
    cleaned = event_log.redact(f"curl failed with {text} set")
    assert "s3cr3tvalue" not in cleaned
    assert cleaned.endswith("[redacted] set")


def test_gh_command_lines_keep_non_secret_values_without_ellipses() -> None:
    from metabrowser.builtin_plugins.github import pull_cores

    long_cursor = "Y3Vyc29yOnYyOpK5MjAyNi0xMi0yN1QyMzowMDowMFo=" + ("A" * 240)
    args = [
        "api",
        "graphql",
        "--hostname",
        "github.com",
        "--method",
        "POST",
        "--include",
        "-f",
        "query=query PullCore($owner:String!,$name:String!,$number:Int!) { viewer { login } }",
        "-f",
        "owner=octocat",
        "-f",
        "name=metabrowser",
        "-F",
        "number=7",
        "-f",
        f"cursor={long_cursor}",
        "-H",
        "X-GitHub-Api-Version: 2022-11-28",
        "-H",
        'If-None-Match: W/"abc"',
        "--jq",
        ".data.repository",
        "repos/o/r/pulls/7/files?per_page=100",
    ]
    logged = gh_module.loggable_args(args)
    assert logged == args
    assert all("…" not in word for word in logged)

    # Even a 25-PR batch (63 words + 32 KB GraphQL query) keeps every argument without `…`.
    batch_args = [
        "api",
        "graphql",
        "--hostname",
        "github.com",
        "--method",
        "POST",
        "--include",
        "-f",
        f"query={pull_cores._batch_query(25)}",  # pyright: ignore[reportPrivateUsage]
        "-f",
        "owner=octocat",
        "-f",
        "name=metabrowser",
        *[item for i in range(25) for item in ("-F", f"p{i}={1000 + i}")],
    ]
    logged_batch = gh_module.loggable_args(batch_args)
    assert logged_batch == batch_args
    assert "p24=1024" in logged_batch
    assert all("…" not in word for word in logged_batch)


def test_gh_command_lines_redact_sensitive_headers_fields_and_embedded_secrets() -> None:
    token = "ghp_" + "a" * 36
    args = [
        "api",
        "-H",
        f"Authorization: Bearer {token}",
        "-H",
        "Proxy-Authorization: Basic dXNlcjpwYXNz",
        "-H",
        "Cookie: session=topsecret; other=alsosecret",
        "-H",
        "Set-Cookie: sid=xyz123",
        "-H",
        "X-Api-Key: sk-secret-key",
        "-H",
        "X-Auth-Token: raw-auth-token",
        "--header=Authorization: Bearer inline-secret",
        "-f",
        "token=my-secret-token",
        "-f",
        "access_token=my-access-token",
        "-f",
        "password=hunter2",
        "-f",
        "client_secret=very-secret",
        "--field=api_key=sk-field-secret",
        "-f",
        "author=octocat",
        "-f",
        f"note=https://user:pass@github.com/o/r {token}",
    ]
    logged = gh_module.loggable_args(args)
    joined = "\n".join(logged)
    for leaked in (
        token,
        "dXNlcjpwYXNz",
        "topsecret",
        "alsosecret",
        "xyz123",
        "sk-secret-key",
        "raw-auth-token",
        "inline-secret",
        "my-secret-token",
        "my-access-token",
        "hunter2",
        "very-secret",
        "sk-field-secret",
        "user:pass",
    ):
        assert leaked not in joined
    assert "Authorization: [redacted]" in logged
    assert "Proxy-Authorization: [redacted]" in logged
    assert "Cookie: [redacted]" in logged
    assert "Set-Cookie: [redacted]" in logged
    assert "X-Api-Key: [redacted]" in logged
    assert "X-Auth-Token: [redacted]" in logged
    assert "--header=Authorization: [redacted]" in logged
    assert "token=[redacted]" in logged
    assert "access_token=[redacted]" in logged
    assert "password=[redacted]" in logged
    assert "client_secret=[redacted]" in logged
    assert "--field=api_key=[redacted]" in logged
    # Non-secret field whose name merely starts with `auth` (`author`) is preserved.
    assert "author=octocat" in logged
    assert "note=https://[credentials]@github.com/o/r [token]" in logged


def test_gh_loggable_args_redacts_compound_headers_session_fields_and_attached_short_flags() -> (
    None
):
    """A2: compound headers, authorization/session fields, and Cobra/pflag attached short
    options (`-H...`, `-f...`, `-F...`) are always redacted while non-secret options stay."""

    args = [
        "api",
        "repos/o/r",
        "-H",
        "X-CSRFToken: SECRET_CSRF",
        "-H",
        "X-AccessToken: SECRET_ACCESS",
        "-H",
        "X-ClientSecret: SECRET_CLIENT",
        "-H",
        "X-SessionId: SECRET_SESSID",
        "-H",
        "X-MyApiKey: SECRET_MYAPI",
        "-H",
        "X-GitHub-Api-Version: 2022-11-28",
        "-f",
        "authorization=SECRET_AUTH_FIELD",
        "-f",
        "session=SECRET_SESSION_FIELD",
        "-f",
        "session_id=SECRET_SESSION_ID",
        "-HAuthorization: Custom SECRET_ATTACHED_AUTH",
        "-HCookie: a=1; b=SECRET_ATTACHED_COOKIE",
        "-H=X-Api-Key: SECRET_EQ_HEADER",
        "-fauth=SECRET_ATTACHED_F_AUTH",
        "-f=token=SECRET_EQ_FIELD",
        "-Fcredential=SECRET_ATTACHED_CRED",
        "-fprivate_key=SECRET_ATTACHED_PRIVKEY",
        "-fauthor=octocat",
    ]
    logged = gh_module.loggable_args(args)
    joined = "\n".join(logged)
    for leaked in (
        "SECRET_CSRF",
        "SECRET_ACCESS",
        "SECRET_CLIENT",
        "SECRET_SESSID",
        "SECRET_MYAPI",
        "SECRET_AUTH_FIELD",
        "SECRET_SESSION_FIELD",
        "SECRET_SESSION_ID",
        "SECRET_ATTACHED_AUTH",
        "SECRET_ATTACHED_COOKIE",
        "SECRET_EQ_HEADER",
        "SECRET_ATTACHED_F_AUTH",
        "SECRET_EQ_FIELD",
        "SECRET_ATTACHED_CRED",
        "SECRET_ATTACHED_PRIVKEY",
    ):
        assert leaked not in joined
    assert "X-CSRFToken: [redacted]" in logged
    assert "X-AccessToken: [redacted]" in logged
    assert "X-ClientSecret: [redacted]" in logged
    assert "X-SessionId: [redacted]" in logged
    assert "X-MyApiKey: [redacted]" in logged
    assert "X-GitHub-Api-Version: 2022-11-28" in logged
    assert "authorization=[redacted]" in logged
    assert "session=[redacted]" in logged
    assert "session_id=[redacted]" in logged
    assert "-HAuthorization: [redacted]" in logged
    assert "-HCookie: [redacted]" in logged
    assert "-H=X-Api-Key: [redacted]" in logged
    assert "-fauth=[redacted]" in logged
    assert "-f=token=[redacted]" in logged
    assert "-Fcredential=[redacted]" in logged
    assert "-fprivate_key=[redacted]" in logged
    assert "-fauthor=octocat" in logged


def test_redact_secrets_clears_multi_cookie_and_comma_authorization_headers() -> None:
    """A3: multi-cookie `Cookie:` / `Set-Cookie:` and comma-delimited `Authorization:` schemes
    are redacted to end of line without leaking trailing segments."""

    cookie = event_log.redact_secrets("Cookie: sid=abc; _gh_sess=SUPERSECRET; theme=dark")
    assert cookie == "Cookie: [redacted]"
    set_cookie = event_log.redact_secrets("Set-Cookie: a=1; b=SUPERSECRET; HttpOnly")
    assert set_cookie == "Set-Cookie: [redacted]"
    digest = event_log.redact_secrets(
        'Authorization: Digest username="alice", realm="gh", response="DEAD_BEEF_SECRET"'
    )
    assert digest == "Authorization: [redacted]"
    aws4 = event_log.redact_secrets(
        "Authorization: AWS4-HMAC-SHA256 Credential=AKIA/2026, Signature=SECRET_SIG"
    )
    assert aws4 == "Authorization: [redacted]"
    # Prose around a secret field still preserves following non-secret words.
    assert (
        event_log.redact_secrets("curl failed with x-api-key: SECRET_VAL set")
        == "curl failed with x-api-key: [redacted] set"
    )


def test_redact_secrets_runs_in_linear_time_on_adversarial_inputs() -> None:
    """A4: `_URL_CREDENTIALS` and secret-field scanning stay strictly O(N) on 64 KiB inputs."""

    import time

    adversarial = [
        "a-" * 32_000,
        "a-" * 32_000 + " https://user@host",
        "token" * 12_000,
        "token" * 12_000 + "=secret_value",
    ]
    for sample in adversarial:
        started = time.perf_counter()
        result = event_log.redact_secrets(sample)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        assert elapsed_ms < 150.0, f"redact_secrets took {elapsed_ms:.1f} ms on {len(sample)} chars"
        assert "secret_value" not in result


def test_git_loggable_args_preserve_full_command_and_redact_secrets() -> None:
    from metabrowser.git.process import _loggable  # pyright: ignore[reportPrivateUsage]

    refspecs = [f"+refs/pull/{i}/head:refs/remotes/origin/pr/{i}" for i in range(1, 35)]
    long_format = "--format=" + ("x" * 240)
    args = [
        "-c",
        "core.fsmonitor=false",
        "fetch",
        "--prune",
        long_format,
        "https://x-access-token:ghp_" + ("b" * 36) + "@github.com/octo/demo.git",
        *refspecs,
    ]
    logged = _loggable(args, None)["args"]
    assert isinstance(logged, list)
    assert logged[0] == "fetch"
    assert long_format in logged
    assert "https://[credentials]@github.com/octo/demo.git" in logged
    assert refspecs[-1] in logged
    assert all("…" not in word for word in logged)

    # A3: post-subcommand `-c`/`--config` extraheader, `git config http.extraheader`, and
    # no-subcommand invocations (`_command_index` is None) never leak header values.
    clone_logged = _loggable(
        [
            "clone",
            "-c",
            "http.extraheader=X-Custom-Auth: Key SUPERSECRET_CLONE",
            "--config=http.https://github.com/.extraheader=X-Api-Key: Key SUPERSECRET_URL",
            "-chttp.extraheader=Bearer SUPERSECRET_ATTACHED",
            "https://github.com/octo/demo.git",
        ],
        None,
    )["args"]
    assert isinstance(clone_logged, list)
    assert "SUPERSECRET_CLONE" not in "\n".join(clone_logged)
    assert "SUPERSECRET_URL" not in "\n".join(clone_logged)
    assert "SUPERSECRET_ATTACHED" not in "\n".join(clone_logged)
    assert "http.extraheader=[redacted]" in clone_logged
    assert "--config=http.https://github.com/.extraheader=[redacted]" in clone_logged
    assert "-chttp.extraheader=[redacted]" in clone_logged

    config_logged = _loggable(
        ["config", "http.extraheader", "X-Custom: Key SUPERSECRET_CFG"], None
    )["args"]
    assert config_logged == ["config", "http.extraheader", "[redacted]"]

    # B3 & C1: `git config` boolean/valued flags (`--expiry-date`, `-f`/`--file`, `-t`/`--type`,
    # `--value`, `--url`) and Git 2.46+ `git config set`.
    for cfg_args in (
        ["config", "--file", "/tmp/gitcfg", "http.extraheader", "X-Custom: SECRET_B3_FILE"],
        ["config", "-f", "/tmp/gitcfg", "http.extraheader", "X-Custom: SECRET_B3_F"],
        ["config", "-t", "string", "http.extraheader", "X-Custom: SECRET_C1_T"],
        ["config", "--type", "string", "http.extraheader", "X-Custom: SECRET_B3_TYPE"],
        ["config", "--type=string", "http.extraheader", "X-Custom: SECRET_B3_TYPEEQ"],
        ["config", "--expiry-date", "http.extraheader", "X-Custom: SECRET_C1_EXPIRY"],
        ["config", "--url", "https://github.com/", "http.extraheader", "X-Custom: SECRET_C1_URL"],
        ["config", "set", "http.extraheader", "X-Custom: SECRET_B3_SET"],
        [
            "config",
            "set",
            "--value",
            "token",
            "http.extraheader",
            "X-Custom: SECRET_C1_VALUE",
        ],
        [
            "config",
            "set",
            "--file",
            "/tmp/gitcfg",
            "http.https://github.com/.extraheader",
            "X-Custom: SECRET_B3_SET_URL",
        ],
    ):
        cfg_logged = _loggable(cfg_args, None)["args"]
        assert isinstance(cfg_logged, list)
        assert "SECRET_B3_" not in "\n".join(cfg_logged)
        assert "SECRET_C1_" not in "\n".join(cfg_logged)
        assert cfg_logged[-1] == "[redacted]"
    # Non-secret `git config --get` stays intact.
    assert _loggable(["config", "--get", "user.name"], None)["args"] == [
        "config",
        "--get",
        "user.name",
    ]

    no_cmd_logged = _loggable(
        [
            "-c",
            "http.extraheader=Authorization: Bearer SUPERSECRET_NOCMD",
            "--config-env=http.extraheader=MY_HDR_ENV",
            "--version",
        ],
        None,
    )["args"]
    assert no_cmd_logged == ["--version"]


def test_pull_cores_25_batch_fits_within_max_line_bytes_untruncated(
    sink: event_log.EventLog,
) -> None:
    from metabrowser.builtin_plugins.github import pull_cores

    batch_args = gh_module.loggable_args(
        [
            "api",
            "graphql",
            "--hostname",
            "github.com",
            "--method",
            "POST",
            "--include",
            "-f",
            f"query={pull_cores._batch_query(25)}",  # pyright: ignore[reportPrivateUsage]
            "-f",
            "owner=octocat",
            "-f",
            "name=metabrowser",
            *[item for i in range(25) for item in ("-F", f"p{i}={1000 + i}")],
        ]
    )
    with event_log.span("subprocess", "gh api", attrs={"args": batch_args}):
        pass
    (record,) = _records(sink)
    assert "dropped_bytes" not in record["attrs"]
    assert record["attrs"]["args"] == batch_args


def test_segments_roll_and_the_directory_stays_within_its_total(tmp_path: Path) -> None:
    state, directory = _state(tmp_path)
    log = event_log.EventLog(directory, state, max_file_bytes=4096, max_total_bytes=12_000)
    with event_log.installed(log):
        for index in range(200):
            with event_log.span("request", f"GET /{index}"):
                pass
    log.close()
    files = event_log.list_files(directory)
    assert len(files) >= 2
    assert sum(f.bytes for f in files) <= 12_000 + 4096
    assert all(f.bytes <= 4096 for f in files)
    assert log.path is not None and log.path.name in {f.name for f in files}
    assert [f.segment for f in files] == sorted((f.segment for f in files), reverse=True)


def test_an_oversized_record_keeps_its_core_fields(sink: event_log.EventLog) -> None:
    with event_log.span("job", "huge", attrs={"blob": "x" * (2 * event_log.MAX_LINE_BYTES)}):
        pass
    (record,) = _records(sink)
    assert record["name"] == "huge"
    assert record["outcome"] == "ok"
    assert set(record["attrs"]) == {"dropped_bytes"}


def test_an_oversized_name_is_cut_so_the_line_stays_within_its_bound(
    sink: event_log.EventLog,
) -> None:
    with event_log.span("request", "GET /" + "n" * (event_log.MAX_LINE_BYTES + 1024)):
        pass
    assert sink.path is not None
    (line,) = sink.path.read_bytes().splitlines()
    assert len(line) + 1 <= event_log.MAX_LINE_BYTES
    record = json.loads(line)
    assert record["name"].startswith("GET /nnn")
    assert set(record["attrs"]) == {"dropped_bytes"}


# ── failures of the log itself ────────────────────────────────


def test_text_that_cannot_be_encoded_is_escaped_and_never_fails_the_work(
    sink: event_log.EventLog,
) -> None:
    """Git output decoded with surrogateescape holds lone surrogates, which UTF-8 refuses."""

    odd = b"na\xefve".decode("utf-8", errors="surrogateescape")
    with (
        pytest.raises(RuntimeError, match="broken"),
        event_log.span("job", f"read {odd}", attrs={"path": odd}),
    ):
        raise RuntimeError(f"broken {odd}")
    (record,) = _records(sink)
    assert record["outcome"] == "failed"
    assert record["name"] == f"read {odd}"
    assert record["attrs"]["path"] == odd
    assert record["attrs"]["error"] == f"RuntimeError: broken {odd}"


def test_a_record_that_cannot_be_encoded_is_dropped_without_raising(
    sink: event_log.EventLog,
) -> None:
    cycle: list[object] = []
    cycle.append(cycle)
    event_log.mark("lifecycle", "cycle", value=cycle)
    event_log.mark("lifecycle", "after")
    assert [r["name"] for r in _records(sink)] == ["after"]


def test_a_failed_or_short_write_pauses_the_log_and_a_fresh_segment_resumes_it(
    sink: event_log.EventLog, monkeypatch: pytest.MonkeyPatch
) -> None:
    event_log.mark("lifecycle", "before")
    first = sink.path
    assert first is not None
    target = sink._fd
    real_write = os.write

    def short(fd: int, data: bytes) -> int:
        return real_write(fd, data[:5]) if fd == target else real_write(fd, data)

    monkeypatch.setattr(event_log.os, "write", short)
    event_log.mark("lifecycle", "torn")
    monkeypatch.setattr(event_log.os, "write", real_write)
    # Paused: the route names no file, and records wait for the backoff.
    assert sink.path is None
    event_log.mark("lifecycle", "during backoff")
    assert sink.path is None
    sink._retry_at = 0.0  # the backoff has passed
    event_log.mark("lifecycle", "after")
    assert sink.path is not None and sink.path != first
    assert [r["name"] for r in _records(sink)] == ["after"]
    # A write that raises pauses it the same way.
    assert sink._fd is not None
    os.close(sink._fd)
    event_log.mark("lifecycle", "into a closed descriptor")
    assert sink.path is None
    assert sink._retry_s == 2 * event_log.RETRY_FIRST_S


def test_one_servers_prune_keeps_another_live_servers_segment(tmp_path: Path) -> None:
    """An idle server's segment has the oldest time; a busy one's prune must keep it."""

    state, directory = _state(tmp_path)
    idle = event_log.EventLog(directory, state, clock=lambda: 1_700_000_000.0)
    idle.write(idle.record("mark", "lifecycle", "server.start"))
    assert idle.path is not None
    long_ago = time.time() - 3600
    os.utime(idle.path, (long_ago, long_ago))
    # A segment of a server that has stopped, older still: no process has this pid.
    stopped = directory / "events-20231114T000000Z-p99999999-000.jsonl"
    stopped.write_bytes(b"{}\n" * 4000)
    os.utime(stopped, (long_ago - 60, long_ago - 60))
    busy = event_log.EventLog(
        directory,
        state,
        max_file_bytes=4096,
        max_total_bytes=12_000,
        clock=lambda: 1_700_000_100.0,
    )
    with event_log.installed(busy):
        for index in range(200):
            with event_log.span("request", f"GET /{index}"):
                pass
    busy.close()
    names = {f.name for f in event_log.list_files(directory)}
    assert idle.path.name in names
    assert stopped.name not in names
    with event_log.installed(idle):
        status, answer = read_log(parse_query({}), state=state, directory=directory)
    assert status == 200
    assert answer["writing"] == answer["file"] == idle.path.name
    assert [e["name"] for e in answer["events"]] == ["server.start"]
    idle.close()


def test_a_segment_deleted_while_open_is_replaced_and_the_route_reads_the_newest(
    sink: event_log.EventLog,
) -> None:
    other = event_log.EventLog(sink.directory, sink.directory.parent, clock=lambda: 1.0e9)
    other.write(other.record("mark", "lifecycle", "other.start"))
    assert other.path is not None
    first = sink.path
    assert first is not None
    first.unlink()
    status, answer = read_log(
        parse_query({}), state=sink.directory.parent, directory=sink.directory
    )
    assert status == 200
    assert answer["writing"] == first.name
    assert answer["file"] == other.path.name
    sink.check_file()
    assert sink.path is not None and sink.path != first and sink.path.exists()
    event_log.mark("lifecycle", "after")
    assert [r["name"] for r in _records(sink)] == ["after"]
    other.close()


def test_a_job_cancelled_before_its_first_step_leaves_no_span_open(
    sink: event_log.EventLog,
) -> None:
    async def scenario() -> None:
        async def refresh() -> None:
            return None

        work = refresh()
        task = asyncio.create_task(event_log.job(work, "refresh"))
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        work.close()

    asyncio.run(scenario())
    assert event_log.open_spans() == []
    assert _named(sink, "refresh") == []


def test_closing_a_log_ends_its_spans_in_it_when_it_is_not_the_processs(
    tmp_path: Path,
) -> None:
    state, directory = _state(tmp_path)
    log = event_log.EventLog(directory, state)
    with event_log.installed(log):
        event_log.begin("job", "refresh", announce=True)
    log.close()
    assert [(r["event"], r.get("outcome")) for r in _named(log, "refresh")] == [
        ("start", None),
        ("end", "abandoned"),
    ]


def test_a_refresh_failure_is_the_jobs_even_when_its_stamp_is_not_written(
    sink: event_log.EventLog, tmp_path: Path
) -> None:
    stamp = PullRefreshStamp(
        outcome="network_error", message="gh did not answer within 15 s", at="2026-11-19T21:00:00Z"
    )
    with event_log.span("job", "files"):
        pull_list.write_files_refresh(
            tmp_path / "home", "github-com-octo-demo-46386669dc0", 7, stamp, persist=False
        )
    (record,) = _named(sink, "files")
    assert record["outcome"] == "failed"
    assert record["attrs"]["failure"] == "network_error"


@pytest.mark.parametrize("status", [None, 200])
def test_a_cancelled_request_is_cancelled_before_or_after_its_answer_began(
    sink: event_log.EventLog, status: int | None
) -> None:
    span = event_log.begin("request", "GET /slow")
    _end_request_span(
        span,
        status=status,
        body_bytes=0,
        start_ms=None,
        query="",
        record=Record(),
        failure=asyncio.CancelledError(),
    )
    (record,) = _named(sink, "GET /slow")
    assert record["outcome"] == "cancelled"
    assert "error" not in record["attrs"]


def test_open_log_is_owner_only_and_off_when_the_environment_says_so(tmp_path: Path) -> None:
    environ = {"METABROWSER_STATE_DIR": str(tmp_path / "state"), "METABROWSER_EVENT_LOG": "0"}
    assert event_log.open_log(served="/x", version="0", environ=environ) is None
    environ["METABROWSER_EVENT_LOG"] = "1"
    opened = event_log.open_log(served="/x", version="0", environ=environ)
    try:
        assert opened is not None and opened.path is not None
        assert stat.S_IMODE(opened.path.stat().st_mode) == 0o600
        assert stat.S_IMODE(opened.path.parent.stat().st_mode) == 0o700
        assert event_log.parse_file_name(opened.path.name) is not None
        first = json.loads(opened.path.read_text().splitlines()[0])
        assert (first["event"], first["name"]) == ("mark", "server.start")
        assert first["attrs"] == {"served": "/x", "version": "0"}
    finally:
        event_log.close_log()
    assert not event_log.enabled()


@pytest.mark.parametrize("below", ["", "nested"])
def test_a_server_whose_folder_is_the_event_log_opens_none_and_says_why(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, below: str
) -> None:
    """Browsing the log from the folder it lives in must not write to the files it shows:
    each request would be recorded in the segment on screen, which the page then asks again
    for. A server in that position opens no log and says so, in the log and for the page."""

    state = tmp_path / "state"
    environ = {"METABROWSER_STATE_DIR": str(state), "METABROWSER_EVENT_LOG": "1"}
    served = state / "events" / below
    caplog.set_level(logging.WARNING, logger="metabrowser.event_log")
    assert (
        event_log.open_log(
            served=str(served), version="0", served_directory=served, environ=environ
        )
        is None
    )
    assert not event_log.enabled()
    reason = event_log.off_reason()
    assert reason is not None and "event log's own" in reason
    assert any(
        record.levelno == logging.WARNING and "serving without an event log" in record.getMessage()
        for record in caplog.records
    )
    assert not (state / "events").exists(), "nothing was created for a log that was not opened"
    assert not event_log.quiet_request("/api/files", "path=/events")


@pytest.mark.parametrize("ancestor", ["state", "tmp", "elsewhere"])
def test_a_server_whose_folder_holds_the_event_log_records_but_not_reads_of_it(
    tmp_path: Path, ancestor: str
) -> None:
    """``metab ~`` (any folder above the state directory) logs normally; only requests whose
    target is inside the events directory write no record, which is what breaks the loop."""

    state = tmp_path / "state"
    root = {"state": state, "tmp": tmp_path, "elsewhere": tmp_path / "elsewhere"}[ancestor]
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    root.chmod(0o700)
    environ = {"METABROWSER_STATE_DIR": str(state), "METABROWSER_EVENT_LOG": "1"}
    opened = event_log.open_log(
        served=str(root), version="0", served_directory=root, environ=environ
    )
    try:
        assert opened is not None and event_log.enabled()
        assert event_log.off_reason() is None
        holds = ancestor != "elsewhere"
        relative = state.relative_to(root).as_posix() if holds else "state"
        events = f"/{relative}/events" if relative != "." else "/events"
        segment = f"{events}/{opened.path.name}" if opened.path else events
        assert event_log.quiet_request("/api/plugin/event-log/timeline", f"path={segment}") is holds
        assert event_log.quiet_request("/api/files", f"path={events}") is holds
        assert event_log.quiet_request(f"/raw/{segment.lstrip('/')}", "") is holds
        assert event_log.quiet_request(f"/view/{segment.lstrip('/')}", "") is holds
        # Everything else, even beside the log, is recorded as usual.
        assert not event_log.quiet_request("/api/files", f"path=/{relative}")
        assert not event_log.quiet_request("/api/files", "path=/notes/a.md")
        assert not event_log.quiet_request("/api/info", "")
        # A symlink inside the folder that leads into the events directory is the same target.
        if holds:
            (root / "link").symlink_to(state / "events")
            assert event_log.quiet_request("/api/files", "path=/link")
            assert event_log.quiet_request("/api/files", "path=/../../../../../..") is False
    finally:
        event_log.close_log()
    assert not event_log.quiet_request("/api/files", "path=/events"), "closed: nothing is quiet"


def test_the_request_log_skips_what_reads_the_log_and_records_the_rest(tmp_path: Path) -> None:
    """The loop the narrowed rule breaks, end to end: a server in the folder above the state
    directory shows the log it is writing, and its reads of it leave no record."""

    root = tmp_path / "home"
    root.mkdir(mode=0o700)
    state = root / "state"
    environ = {"METABROWSER_STATE_DIR": str(state), "METABROWSER_EVENT_LOG": "1"}
    opened = event_log.open_log(
        served=str(root), version="0", served_directory=root, environ=environ
    )
    assert opened is not None and opened.path is not None

    async def answer(_request: Request) -> Response:
        return Response("ok")

    app = Starlette(
        routes=[
            Route("/api/plugin/event-log/timeline", answer),
            Route("/api/info", answer),
            Route("/raw/{name:path}", answer),
        ],
        middleware=[Middleware(_SlowRequestLogMiddleware, threshold_ms=60_000, verbose=False)],
    )
    try:
        client = TestClient(app)
        inside = f"/state/events/{opened.path.name}"
        assert (
            client.get("/api/plugin/event-log/timeline", params={"path": inside}).status_code == 200
        )
        assert client.get(f"/raw{inside}").status_code == 200
        assert (
            client.get("/api/plugin/event-log/timeline", params={"path": "/notes/a.md"}).status_code
            == 200
        )
        assert client.get("/api/info").status_code == 200
        names = [record["name"] for record in _records(opened) if record["kind"] == "request"]
        assert names == ["GET /api/plugin/event-log/timeline", "GET /api/info"]
    finally:
        event_log.close_log()


def test_a_log_turned_off_by_the_environment_says_so(tmp_path: Path) -> None:
    environ = {"METABROWSER_STATE_DIR": str(tmp_path / "state"), "METABROWSER_EVENT_LOG": "0"}
    assert event_log.open_log(served="/x", version="0", environ=environ) is None
    assert event_log.off_reason() == "METABROWSER_EVENT_LOG turns it off"
    disabled = event_log.health()
    assert disabled.role == "served"
    assert disabled.policy == "disabled"
    assert disabled.policy_source == "environment"
    assert disabled.writer == "not_started"
    assert disabled.segment is None
    assert disabled.reason == "METABROWSER_EVENT_LOG turns it off"
    environ["METABROWSER_EVENT_LOG"] = "1"
    try:
        opened = event_log.open_log(served="/x", version="0", environ=environ)
        assert opened is not None and opened.path is not None
        assert event_log.off_reason() is None
        recording = event_log.health()
        assert recording.role == "served"
        assert recording.policy == "enabled"
        assert recording.policy_source == "default"
        assert recording.writer == "recording"
        assert recording.segment == opened.path.name
        assert recording.reason is None
        assert recording.last_error is None
        assert recording.retry_in_s is None
    finally:
        event_log.close_log()


def test_health_separates_one_shot_suppression_startup_failure_and_pause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # One-shot without open_log: respects environment without creating storage.
    state = tmp_path / "state"
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(state))
    monkeypatch.setenv("METABROWSER_EVENT_LOG", "1")
    one_shot = event_log.health()
    assert one_shot == event_log.HealthSnapshot(
        role="one_shot",
        policy="enabled",
        policy_source="default",
        writer="not_started",
    )
    assert not state.exists(), "health() must not probe or create storage"

    monkeypatch.setenv("METABROWSER_EVENT_LOG", "0")
    one_shot_off = event_log.health()
    assert one_shot_off.role == "one_shot"
    assert one_shot_off.policy == "disabled"
    assert one_shot_off.policy_source == "environment"
    assert one_shot_off.writer == "not_started"

    # Self-observation suppression.
    served = state / "events"
    environ = {"METABROWSER_STATE_DIR": str(state), "METABROWSER_EVENT_LOG": "1"}
    try:
        assert (
            event_log.open_log(
                served=str(served), version="0", served_directory=served, environ=environ
            )
            is None
        )
        suppressed = event_log.health()
        assert suppressed.role == "served"
        assert suppressed.policy == "suppressed"
        assert suppressed.policy_source == "served_directory"
        assert suppressed.writer == "not_started"
        assert suppressed.segment is None
        assert suppressed.reason is not None and "event log's own" in suppressed.reason
    finally:
        event_log.close_log()

    # Startup failure.
    def fail_storage(_path: Path) -> None:
        raise OSError("permission denied")

    monkeypatch.setattr(home, "ensure_storage_root", fail_storage)
    try:
        assert event_log.open_log(served="/x", version="0", environ=environ) is None
        failed = event_log.health()
        assert failed.role == "served"
        assert failed.policy == "startup_failed"
        assert failed.policy_source == "startup"
        assert failed.writer == "unavailable"
        assert failed.segment is None
        assert failed.last_error == "OSError: permission denied"
    finally:
        event_log.close_log()


def test_health_tracks_write_pause_and_recovery(
    sink: event_log.EventLog, monkeypatch: pytest.MonkeyPatch
) -> None:
    initial = event_log.health()
    assert sink.path is not None
    assert initial.writer == "recording"
    assert initial.segment == sink.path.name
    assert initial.last_error is None
    assert initial.retry_in_s is None

    # Inject write failure -> paused with error and retry backoff.
    def fail_write(_fd: int, _data: bytes) -> int:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "write", fail_write)
    event_log.mark("lifecycle", "test.fail")
    paused = event_log.health()
    assert paused.role == "served"
    assert paused.policy == "enabled"
    assert paused.writer == "paused"
    assert paused.segment is None
    assert paused.last_error is not None and "No space left on device" in paused.last_error
    assert paused.retry_in_s is not None and paused.retry_in_s >= 0.0

    # Recovery after backoff clears last_error and retry_in_s.
    monkeypatch.undo()
    sink._retry_at = 0.0
    event_log.mark("lifecycle", "test.recover")
    recovered = event_log.health()
    assert sink.path is not None
    assert recovered.writer == "recording"
    assert recovered.segment == sink.path.name
    assert recovered.last_error is None
    assert recovered.retry_in_s is None


def test_health_tracks_short_write_pause(
    sink: event_log.EventLog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "write", lambda _fd, _data: 1)
    event_log.mark("lifecycle", "test.short")
    paused = event_log.health()
    assert paused.writer == "paused"
    assert paused.segment is None
    assert paused.last_error is not None and paused.last_error.startswith("short write: 1 of ")
    assert paused.retry_in_s is not None


def test_a_stop_from_the_signal_handler_abandons_what_was_running(
    sink: event_log.EventLog,
) -> None:
    event_log.begin("job", "refresh", announce=True)
    sink.close_from_signal_handler()
    *_, abandoned, stop = _records(sink)
    assert (abandoned["name"], abandoned["outcome"]) == ("refresh", "abandoned")
    assert stop["name"] == "server.stop"


def test_a_blocked_event_loop_is_an_open_loop_span(sink: event_log.EventLog) -> None:
    async def scenario() -> None:
        sink.watch_loop(asyncio.get_running_loop())
        sink._ping_loop()
        ping = sink._ping
        assert ping is not None
        # The loop has not run the ping yet: as far as the watcher knows, it is blocked.
        sink.check_open(now=ping.started + 2.5)
        await asyncio.sleep(0.01)
        assert sink._ping is None

    asyncio.run(scenario())
    records = _named(sink, "event_loop.turn")
    # Its open record, and no end: a turn quicker than the threshold writes none.
    assert [r["event"] for r in records] == ["open"]
    assert records[0]["kind"] == "loop"


# ── the route ─────────────────────────────────────────────────


def test_the_query_refuses_what_it_cannot_apply() -> None:
    for params, message in [
        ({"kind": "job,nope"}, "kind must be among"),
        ({"limit": "0"}, "limit must be from 1"),
        ({"min_ms": "-1"}, "min_ms must be"),
        ({"file": "../x"}, "file must name"),
        ({"sort": "name"}, "sort must be"),
        ({"bogus": "1"}, "unknown parameter bogus"),
        # str.isdigit takes a superscript two, which int() refuses.
        ({"limit": "\u00b2"}, "limit must be a whole number"),
        ({"span": "9" * 5000}, "span must be a whole number"),
    ]:
        with pytest.raises(QueryError, match=message):
            parse_query(params)


def test_the_route_reads_the_writing_segment_with_filters_and_open_spans(
    sink: event_log.EventLog,
) -> None:
    with event_log.span("subprocess", "gh auth") as quick:
        quick.end("timeout")
    with event_log.span("request", "GET /quick"):
        pass
    stuck = event_log.begin("job", "stuck", announce=True)
    assert sink.path is not None
    status, answer = read_log(
        parse_query({"outcome": "timeout"}), state=sink.directory.parent, directory=sink.directory
    )
    assert status == 200
    assert answer["writing"] == answer["file"] == sink.path.name
    assert [e["name"] for e in answer["events"]] == ["gh auth"]
    assert (answer["scanned"], answer["matched"]) == (3, 1)
    assert [s["name"] for s in answer["open"]] == ["stuck"]
    status, answer = read_log(
        parse_query({"span": str(stuck.id)}), state=sink.directory.parent, directory=sink.directory
    )
    assert [e["event"] for e in answer["events"]] == ["start"]
    stuck.end()


def test_the_route_says_a_missing_log_is_absent(tmp_path: Path) -> None:
    status, answer = read_log(
        parse_query({}), state=tmp_path / "state", directory=tmp_path / "state" / "events"
    )
    assert status == 200
    assert (answer["state"], answer["files"], answer["file"], answer["events"]) == (
        "absent",
        [],
        None,
        [],
    )
    assert answer["skipped_other_version"] == 0
    assert answer["foreign_versions"] == {}
    assert answer["writing"] is None


def test_parse_lines_with_stats_and_read_log_report_foreign_versions(
    tmp_path: Path,
) -> None:
    data = b"\n".join(
        [
            b'{"v": 1, "ts": "2026-11-19T21:00:00Z", "event": "end", "kind": "request", "name": "ok"}',
            b'{"v": 2, "ts": "2026-11-19T21:00:01Z", "event": "end", "kind": "request", "name": "v2"}',
            b'{"v": 2, "ts": "2026-11-19T21:00:02Z", "event": "end", "kind": "request", "name": "v2b"}',
            b'{"v": true, "event": "mark"}',
            b'{"truncated": ',
        ]
    )
    parsed = event_log.parse_lines_with_stats(data)
    assert len(parsed.records) == 1
    assert parsed.skipped_other_version == 3
    assert parsed.foreign_versions == {"2": 2, "True": 1}

    state = tmp_path / "state"
    home.ensure_storage_root(state)
    home.ensure_private_directory(state, event_log.EVENTS_DIRECTORY)
    directory = state / event_log.EVENTS_DIRECTORY
    segment = directory / "events-20261119T210000Z-p100-000.jsonl"
    segment.write_bytes(data + b"\n")
    segment.chmod(0o600)

    status, answer = read_log(parse_query({}), state=state, directory=directory)
    assert status == 200
    assert answer["scanned"] == 1
    assert answer["skipped_other_version"] == 3
    assert answer["foreign_versions"] == {"2": 2, "True": 1}


def test_event_log_query_supports_tool_filtering_and_validates_tool_ids(
    sink: event_log.EventLog,
) -> None:
    with event_log.span(
        "subprocess",
        "fdu",
        attrs={"tool": "fdu", "traffic": "tool", "args": ["--view=summary"]},
    ):
        pass
    with event_log.span("subprocess", "gh api", attrs={"args": ["api", "user"]}):
        pass
    with event_log.span("subprocess", "git diff", attrs={"args": ["diff", "HEAD"]}):
        pass
    with event_log.span("request", "GET /api/tree"):
        pass

    # Query.describe() omits "tool" when unset and echoes list when set.
    assert "tool" not in parse_query({}).describe()
    q_fdu = parse_query({"tool": "fdu"})
    assert q_fdu.describe()["tool"] == ["fdu"]

    status, answer = read_log(q_fdu, state=sink.directory.parent, directory=sink.directory)
    assert status == 200
    assert [e["name"] for e in answer["events"]] == ["fdu"]

    # Legacy gh/git subprocess records without attrs.tool match by program basename.
    status_gh, answer_gh = read_log(
        parse_query({"tool": "gh,git"}),
        state=sink.directory.parent,
        directory=sink.directory,
    )
    assert status_gh == 200
    assert {e["name"] for e in answer_gh["events"]} == {"gh api", "git diff"}

    for bad_tool in ("BadId", "1tool", "a" * 33, "../evil", "fdu;rm"):
        with pytest.raises(QueryError, match="tool must match"):
            parse_query({"tool": bad_tool})


def test_run_plugin_cli_and_stream_plugin_cli_lines_telemetry_timing_redaction_and_health(
    sink: event_log.EventLog, tmp_path: Path
) -> None:
    from metabrowser import server_timing
    from metabrowser.external_tools import external_tool_registry
    from metabrowser.plugin_loader.manifest import ExternalToolSpec
    from metabrowser.plugin_subprocess import (
        ToolExecutionError,
        run_plugin_cli,
        stream_plugin_cli_lines,
    )

    event_log.reset_activity_meter(clock=None)
    registry = external_tool_registry()
    secret_root = tmp_path / "private-host-root"
    nested_root = secret_root / "sub"
    nested_root.mkdir(parents=True)

    tool_id = "demo_cli"
    registry.register_spec(
        "demo-plugin",
        ExternalToolSpec(
            id=tool_id,
            binary=Path(sys.executable).name,
            display_name="Demo CLI",
            meter_channel="tool",
        ),
    )
    try:
        # 1. Missing binary calls note_tool_failure and raises tool_missing.
        async def missing_scenario() -> None:
            with pytest.raises(ToolExecutionError) as exc_info:
                await run_plugin_cli(
                    "absent_tool_xyz",
                    ["--version"],
                    timeout_s=5.0,
                    max_stdout_bytes=1024,
                )
            assert exc_info.value.code == "tool_missing"
            assert "tool:absent_tool_xyz" in registry.runtime_health_subsystems()

        asyncio.run(missing_scenario())

        # 2. Successful run_plugin_cli: span attrs, path redaction, Server-Timing, ActivityMeter, recovery.
        async def ok_and_stream_scenario() -> None:
            registry.note_tool_failure(tool_id, "prior transient error")
            assert f"tool:{tool_id}" in registry.runtime_health_subsystems()

            record, token = server_timing.begin()
            try:
                res = await run_plugin_cli(
                    tool_id,
                    ["-c", "import sys; print('ok-payload')"],
                    executable=sys.executable,
                    timeout_s=10.0,
                    max_stdout_bytes=4096,
                    log_args=["--root", str(nested_root), "--base", str(secret_root)],
                    redact_paths=(secret_root, nested_root),
                )
                assert res.returncode == 0
                assert res.stdout.strip() == b"ok-payload"

                lines: list[bytes] = []
                rc, _stderr = await stream_plugin_cli_lines(
                    tool_id,
                    ["-c", "print('line1'); print('line2')"],
                    on_line=lines.append,
                    executable=sys.executable,
                    timeout_s=10.0,
                    max_lines=10,
                    log_args=["--stream", str(secret_root / "file.py")],
                    redact_paths=(secret_root,),
                )
                assert rc == 0
                assert lines == [b"line1", b"line2"]
                header = server_timing.header_value(record, 50.0)
                assert f"{tool_id};dur=" in header
                assert 'desc="2 processes"' in header
            finally:
                server_timing.end(record, token)

            assert f"tool:{tool_id}" not in registry.runtime_health_subsystems()

            # 3. Non-zero exit redacts stderr_tail and records runtime failure.
            fail_res = await run_plugin_cli(
                tool_id,
                [
                    "-c",
                    f"import sys; sys.stderr.write('boom at {secret_root}/x.py\\n'); sys.exit(2)",
                ],
                executable=sys.executable,
                timeout_s=10.0,
                max_stdout_bytes=4096,
                redact_paths=(secret_root,),
            )
            assert fail_res.returncode == 2
            subsystems = registry.runtime_health_subsystems()
            assert f"tool:{tool_id}" in subsystems
            detail = str(subsystems[f"tool:{tool_id}"]["detail"])
            assert str(secret_root) not in detail
            assert "<root>/x.py" in detail

            # Recover back to clean health, then cancel an in-flight call: CancelledError must NOT
            # degrade runtime health!
            registry.note_tool_success(tool_id)
            assert f"tool:{tool_id}" not in registry.runtime_health_subsystems()

            task = asyncio.create_task(
                run_plugin_cli(
                    tool_id,
                    ["-c", "import time; time.sleep(30)"],
                    executable=sys.executable,
                    timeout_s=10.0,
                    max_stdout_bytes=4096,
                )
            )
            await asyncio.sleep(0.1)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert f"tool:{tool_id}" not in registry.runtime_health_subsystems()

        asyncio.run(ok_and_stream_scenario())

        tool_records = [r for r in _records(sink) if r.get("name") == tool_id]
        assert len(tool_records) == 4
        first_ok = tool_records[0]
        assert first_ok["outcome"] == "ok"
        assert first_ok["attrs"]["tool"] == tool_id
        assert first_ok["attrs"]["traffic"] == "tool"
        assert first_ok["attrs"]["provider"] == tool_id
        assert first_ok["attrs"]["plugin"] == "demo-plugin"
        assert first_ok["attrs"]["args"] == ["--root", "<root>", "--base", "<root>"]
        assert str(secret_root) not in json.dumps(tool_records)

        failed_rec = tool_records[2]
        assert failed_rec["outcome"] == "failed"
        assert "<root>/x.py" in failed_rec["attrs"]["failure_message"]

        snap = event_log.activity_snapshot()
        assert snap["tools"][tool_id]["ok"] == 2
        assert snap["tools"][tool_id]["errors"] == 1
        assert snap["tools"][tool_id]["bytes_in"] > 0
        assert sum(b[6] for b in snap["buckets"]) == 2
    finally:
        registry.forget("absent_tool_xyz")
        registry.forget(tool_id)
        with registry._lock:  # pyright: ignore[reportPrivateUsage]
            registry._bindings.pop(tool_id, None)  # pyright: ignore[reportPrivateUsage]
        event_log.reset_activity_meter(clock=None)


if sys.platform == "win32":  # pragma: no cover
    pytestmark = pytest.mark.skip(reason="owner-only storage is POSIX")
