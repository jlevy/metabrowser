"""Unit tests for CLI-first presentation and human semantics (:mod:`metabrowser.event_log_semantics`)."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from types import ModuleType
from typing import Any, cast

import pytest

from metabrowser import event_log_semantics as sem_mod
from metabrowser.event_log_semantics import (
    RowSemantics,
    build_caller,
    describe_item,
    describe_job,
    format_full_command,
    register_tool_semantics,
)


def test_gh_api_rest_produces_crisp_cli_full_command_semantics_and_params() -> None:
    args = [
        "api",
        "--hostname",
        "github.com",
        "--method",
        "GET",
        "--include",
        "-H",
        "X-GitHub-Api-Version: 2022-11-28",
        "-H",
        'If-None-Match: W/"etag-123"',
        "repos/jlevy/metabrowser/pulls/1267/files?per_page=100&page=2",
    ]
    sem = describe_item("subprocess", "gh api", {"args": args})
    assert sem.cli == "gh api repos/jlevy/metabrowser/pulls/1267/files?per_page=100&page=2"
    assert sem.summary == "Fetch pull request #1267 files (page 2)"
    assert sem.command is not None
    assert "X-GitHub-Api-Version: 2022-11-28" in sem.command
    assert 'If-None-Match: W/"etag-123"' in sem.command
    assert "…" not in sem.command
    assert sem.params == {
        "endpoint": "repos/jlevy/metabrowser/pulls/1267/files?per_page=100&page=2",
        "method": "GET",
        "hostname": "github.com",
        "headers": {
            "X-GitHub-Api-Version": "2022-11-28",
            "If-None-Match": 'W/"etag-123"',
        },
    }


def test_gh_api_graphql_surfaces_variables_operation_and_untruncated_query() -> None:
    query = (
        "query VisiblePullCores($owner:String!,$name:String!,$p0:Int!,$p1:Int!) {\n"
        "  rateLimit { cost }\n"
        "  repository(owner: $owner, name: $name) { p0: pullRequest(number: $p0) { title } }\n"
        "}"
    )
    args = [
        "api",
        "graphql",
        "--hostname",
        "github.com",
        "--method",
        "POST",
        "--include",
        "-f",
        f"query={query}",
        "-f",
        "owner=jlevy",
        "-f",
        "name=metabrowser",
        "-F",
        "p0=1267",
        "-F",
        "p1=1268",
    ]
    sem = describe_item("subprocess", "gh api", {"args": args})
    assert sem.cli == "gh api graphql -f owner=jlevy -f name=metabrowser -F p0=1267 -F p1=1268"
    assert sem.summary == "Fetch 2 pull request summaries (VisiblePullCores)"
    assert sem.command is not None
    assert query in sem.command
    assert "…" not in sem.command
    assert sem.params == {
        "endpoint": "graphql",
        "method": "POST",
        "hostname": "github.com",
        "operation": "VisiblePullCores",
        "variables": {
            "owner": "jlevy",
            "name": "metabrowser",
            "p0": "1267",
            "p1": "1268",
        },
        "query": query,
    }


@pytest.mark.parametrize(
    ("endpoint", "jq", "expected"),
    [
        ("user", None, "Verify GitHub account"),
        ("repos/o/r", ".size // 0", "Check repository size"),
        ("repos/o/r", None, "Fetch repository metadata"),
        ("repos/o/r/pulls?per_page=1&sort=updated", None, "Check for pull request updates"),
        ("repos/o/r/pulls?per_page=100", None, "List pull requests"),
        ("repos/o/r/pulls/42", None, "Fetch pull request #42"),
        ("repos/o/r/pulls/42/commits?per_page=100", None, "Fetch pull request #42 commits"),
        ("repos/o/r/issues/9/comments", None, "Fetch issue #9 comments"),
        ("repos/o/r/activity?per_page=100", None, "Fetch repository activity"),
        ("repos/o/r/events?per_page=100", None, "Fetch repository events"),
        ("repos/o/r/releases?per_page=100", None, "Fetch repository releases"),
        ("repos/o/r/labels?per_page=100", None, "Fetch repository labels"),
        ("repos/o/r/stacks?per_page=100", None, "Fetch pull request stacks"),
        ("repos/o/r/commits/abcdef1234567/status", None, "Fetch commit abcdef1 status"),
    ],
)
def test_gh_rest_endpoint_summaries(endpoint: str, jq: str | None, expected: str) -> None:
    args = ["api", "--hostname", "github.com", "--method", "GET", "--include"]
    if jq is not None:
        args.extend(["--jq", jq])
    args.append(endpoint)
    sem = describe_item("subprocess", "gh api", {"args": args})
    assert sem.summary == expected


@pytest.mark.parametrize(
    ("args", "expected_cli", "expected_summary"),
    [
        (
            ["fetch", "--prune", "--", "https://github.com/octo/demo.git"],
            "git fetch --prune -- https://github.com/octo/demo.git",
            "Fetch refs from github.com/octo/demo",
        ),
        (
            ["ls-remote", "--heads", "origin"],
            "git ls-remote --heads origin",
            "List remote refs on origin",
        ),
        (
            ["remote", "prune", "origin"],
            "git remote prune origin",
            "Prune remote refs on origin",
        ),
        (
            ["diff-tree", "--raw", "-z", "4922384", "519dabc"],
            "git diff-tree --raw -z 4922384 519dabc",
            "Compare Git trees",
        ),
    ],
)
def test_git_commands_and_summaries(
    args: list[str], expected_cli: str, expected_summary: str
) -> None:
    sem = describe_item("subprocess", f"git {args[0]}", {"args": args})
    assert sem.cli == expected_cli
    assert sem.summary == expected_summary
    assert sem.command == format_full_command("git", args)


def test_job_labels_and_caller_provenance() -> None:
    assert describe_job("pull_cores._prepare", {"key": "o/r:cores"}) == (
        "Prepare pull request summaries"
    )
    assert describe_job("mirror_refresh.MirrorSession._pull_job", {"key": "demo:pull/615"}) == (
        "Refresh pull request #615"
    )
    assert describe_job("pull_files_refresh.refresh_files", {"key": "demo:files/615"}) == (
        "Refresh pull request #615 files"
    )
    assert describe_job("comparison_cache.manifest", {}) == "Build diff file list"

    caller = build_caller(
        [
            ("request", "POST /api/plugin/github/pull-refresh", {"query": "number=615"}),
            (
                "job",
                "mirror_refresh.MirrorSession._pull_job",
                {"key": "demo:pull/615", "queued_ms": 12.34},
            ),
        ]
    )
    assert caller == {
        "job": "mirror_refresh.MirrorSession._pull_job",
        "job_label": "Refresh pull request #615",
        "job_key": "demo:pull/615",
        "queued_ms": 12.3,
        "request": "POST /api/plugin/github/pull-refresh",
        "request_query": "number=615",
    }


def test_gh_auth_status_pairs_valued_flags_cleanly() -> None:
    args = ["auth", "status", "--active", "--hostname", "github.com", "--json", "hosts"]
    sem = describe_item("subprocess", "gh auth", {"args": args})
    assert sem.cli == "gh auth status --active --hostname github.com --json hosts"
    assert sem.summary == "Check active GitHub CLI account"
    assert sem.params == {
        "subcommand": "auth status",
        "hostname": "github.com",
        "flags": ["--active", "--json", "hosts"],
    }


def test_legacy_ellipsis_logs_never_echo_placeholder_values_in_cli_or_params() -> None:
    """Segments written by older builds with `-f query=…` degrade cleanly without echoing `…`."""

    caller = {
        "job": "mirror_refresh.MirrorSession._pull_job",
        "job_label": "Refresh pull request #615",
    }
    sem = describe_item(
        "subprocess", "gh api", {"args": ["api", "graphql", "-f", "query=…"]}, caller=caller
    )
    assert sem.cli == "gh api graphql"
    assert sem.summary == "Refresh pull request #615 (GraphQL)"
    assert sem.params == {"endpoint": "graphql"}


@pytest.mark.parametrize(
    ("args", "expected_summary"),
    [
        (
            ["fetch", "--prune", "https://[credentials]@github.com/octo/demo.git"],
            "Fetch refs from github.com/octo/demo",
        ),
        (
            ["fetch", "ssh://[credentials]@github.com/octo/demo.git"],
            "Fetch refs from github.com/octo/demo",
        ),
        (
            ["ls-remote", "https://[broken"],
            "List remote refs on https://[broken",
        ),
    ],
)
def test_redacted_and_malformed_git_urls_never_crash_describe_item(
    args: list[str], expected_summary: str
) -> None:
    """A1: redacted `[credentials]@` and malformed bracketed URLs never raise ValueError."""

    sem = describe_item("subprocess", f"git {args[0]}", {"args": args})
    assert sem.summary == expected_summary
    assert sem.cli == format_full_command("git", args)


@pytest.mark.parametrize(
    ("args", "expected_flags", "expected_operands", "expected_summary"),
    [
        (["fetch", "-n", "origin"], ["-n"], ["origin"], "Fetch refs from origin"),
        (
            ["clone", "-n", "https://github.com/octo/demo.git", "/tmp/dest"],
            ["-n"],
            ["https://github.com/octo/demo.git", "/tmp/dest"],
            "Clone repository github.com/octo/demo",
        ),
        (
            ["remote", "show", "-n", "origin"],
            ["-n"],
            ["show", "origin"],
            "Inspect remote origin",
        ),
        (
            ["log", "-n", "10", "--oneline"],
            ["-n", "10", "--oneline"],
            [],
            "Read Git commit history",
        ),
        (
            ["rev-list", "-n", "5", "HEAD"],
            ["-n", "5"],
            ["HEAD"],
            "Walk Git revision graph",
        ),
        (
            ["shortlog", "-n", "HEAD"],
            ["-n"],
            ["HEAD"],
            "Run Git (git shortlog)",
        ),
        (
            ["shortlog", "-n", "-s", "HEAD"],
            ["-n", "-s"],
            ["HEAD"],
            "Run Git (git shortlog)",
        ),
    ],
)
def test_git_dash_n_is_subcommand_aware(
    args: list[str],
    expected_flags: list[str],
    expected_operands: list[str],
    expected_summary: str,
) -> None:
    """A8: boolean `-n` in fetch/clone/remote never swallows the remote or URL."""

    sem = describe_item("subprocess", f"git {args[0]}", {"args": args})
    assert sem.params is not None
    assert sem.params.get("flags", []) == expected_flags
    assert sem.params.get("operands", []) == expected_operands
    assert sem.summary == expected_summary


def test_gh_api_short_preview_flag_pairs_its_value() -> None:
    """C3: `-p <preview>` consumes its preview name instead of treating it as the endpoint."""

    sem = describe_item(
        "subprocess",
        "gh api",
        {"args": ["api", "-p", "scarlet-witch", "repos/octo/demo/pulls/7"]},
    )
    assert sem.summary == "Fetch pull request #7"
    assert sem.params == {
        "endpoint": "repos/octo/demo/pulls/7",
        "flags": ["-p", "scarlet-witch"],
    }


def test_register_tool_semantics_dispatches_and_falls_back_gracefully() -> None:
    tool_id = "test_sem_tool"

    def _parser(_name: str, args: Sequence[str]) -> RowSemantics | None:
        if "--extract=graph" in args:
            return RowSemantics(
                cli="test_sem_tool --extract=graph",
                summary="Extract symbol graph",
                params={"mode": "graph"},
            )
        if "--boom" in args:
            raise RuntimeError("broken parser")
        return None

    register_tool_semantics(tool_id, _parser)
    try:
        hit = describe_item(
            "subprocess",
            tool_id,
            {"tool": tool_id, "args": ["--extract=graph", "<root>"]},
        )
        assert hit.cli == "test_sem_tool --extract=graph"
        assert hit.summary == "Extract symbol graph"
        assert hit.params == {"mode": "graph"}
        assert hit.command == "test_sem_tool --extract=graph '<root>'"

        # Returning None falls back to the generic POSIX parser.
        fallback = describe_item(
            "subprocess",
            tool_id,
            {"tool": tool_id, "args": ["--json", "-n", "query", "src/"]},
        )
        assert fallback.summary == "Run test_sem_tool (query)"
        assert fallback.params == {"flags": ["--json", "-n"], "operands": ["query", "src/"]}

        # Raising inside a custom parser never crashes log viewing.
        boom = describe_item(
            "subprocess",
            tool_id,
            {"tool": tool_id, "args": ["--boom", "target"]},
        )
        assert boom.summary == "Run test_sem_tool (target)"
        assert boom.params == {"flags": ["--boom"], "operands": ["target"]}
    finally:
        with sem_mod._TOOL_SEMANTICS_LOCK:  # pyright: ignore[reportPrivateUsage]
            sem_mod._TOOL_SEMANTICS.pop(tool_id, None)  # pyright: ignore[reportPrivateUsage]


def test_lazy_external_tool_registry_semantics_loads_once_and_tolerates_broken_specs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from metabrowser.external_tools import external_tool_registry
    from metabrowser.plugin_loader.manifest import ExternalToolSpec

    mod_name = "metabrowser_test_lazy_sem_mod"
    mod = ModuleType(mod_name)
    calls: list[list[str]] = []

    def _parse(_name: str, args: Sequence[str]) -> RowSemantics:
        calls.append(list(args))
        return RowSemantics(summary=f"Lazy summary ({len(args)} args)", params={"count": len(args)})

    cast(Any, mod).parse_lazy = _parse
    monkeypatch.setitem(sys.modules, mod_name, mod)

    reg = external_tool_registry()
    reg.register_spec(
        "lazy-plugin",
        ExternalToolSpec(
            id="lazy_cli",
            binary="lazy_cli",
            display_name="Lazy CLI",
            semantics=f"{mod_name}:parse_lazy",
        ),
    )
    reg.register_spec(
        "broken-plugin",
        ExternalToolSpec(
            id="broken_cli",
            binary="broken_cli",
            display_name="Broken CLI",
            semantics="nonexistent_metabrowser_module_xyz:missing_fn",
        ),
    )
    try:
        res1 = describe_item(
            "subprocess", "lazy_cli", {"tool": "lazy_cli", "args": ["--fast", "a"]}
        )
        res2 = describe_item("subprocess", "lazy_cli", {"tool": "lazy_cli", "args": ["b"]})
        assert res1.summary == "Lazy summary (2 args)"
        assert res2.summary == "Lazy summary (1 args)"
        assert len(calls) == 2

        # Broken semantics spec degrades cleanly to generic POSIX fallback.
        broken = describe_item(
            "subprocess",
            "broken_cli",
            {"tool": "broken_cli", "args": ["--flag", "--", "-literal"]},
        )
        assert broken.summary == "Run broken_cli (-literal)"
        assert broken.params == {"flags": ["--flag"], "operands": ["-literal"]}
    finally:
        with sem_mod._TOOL_SEMANTICS_LOCK:  # pyright: ignore[reportPrivateUsage]
            sem_mod._TOOL_SEMANTICS.pop("lazy_cli", None)  # pyright: ignore[reportPrivateUsage]
            sem_mod._FAILED_SEMANTICS_SPECS.clear()  # pyright: ignore[reportPrivateUsage]
        with reg._lock:  # pyright: ignore[reportPrivateUsage]
            reg._bindings.pop("lazy_cli", None)  # pyright: ignore[reportPrivateUsage]
            reg._bindings.pop("broken_cli", None)  # pyright: ignore[reportPrivateUsage]


def test_generic_posix_fallback_parses_flags_operands_dashdash_and_version() -> None:
    search = describe_item(
        "subprocess",
        "rg",
        {"args": ["--json", "-i", "--max-count=10", "TODO", "src/"]},
    )
    assert search.cli == "rg --json -i --max-count=10 TODO src/"
    assert search.command == "rg --json -i --max-count=10 TODO src/"
    assert search.summary == "Run rg (TODO)"
    assert search.params == {
        "flags": ["--json", "-i", "--max-count=10"],
        "operands": ["TODO", "src/"],
    }

    version = describe_item("subprocess", "rg", {"args": ["--version"]})
    assert version.summary == "Check rg version"
    assert version.params == {"flags": ["--version"]}
