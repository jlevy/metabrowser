"""CLI-first presentation and human-readable semantics for structured event-log rows.

Computes route-owned presentation fields (:class:`RowSemantics` and caller context) for
:mod:`metabrowser.event_log_views` so both ``metab api /api/event-log/view/*`` and the
browser UI share one source of truth:

- ``cli`` — a scannable single-line CLI invocation (e.g. ``gh api repos/o/r/pulls/7/files``
  or ``git fetch --prune origin``), omitting invariant boilerplate flags (``--hostname
  github.com``, ``--include``, default ``--method``, and multi-line GraphQL ``-f query=...``
  bodies) without ever substituting ``…`` as an argument value.
- ``command`` — the complete, shell-quoted, untruncated CLI command as executed, ready to
  inspect or copy.
- ``summary`` — plain domain-language semantics explaining what the invocation or job is
  doing (e.g. ``Fetch pull request #7 files``, ``Fetch 8 pull request summaries
  (VisiblePullCores)``, ``Fetch refs from github.com/octo/demo``).
- ``params`` — structured parameters parsed from the CLI arguments (endpoint, method,
  hostname, headers, GraphQL operation, variables, full GraphQL query document, ``jq``
  filter, flags, operands).
- ``caller`` — deeper internal context preserved when a remote CLI call is promoted out
  of an internal Python background job (parent job function name, human label, job key,
  enclosing HTTP request, and network-slot queue wait).

Nothing here performs I/O or mutates records; unknown commands and jobs degrade cleanly.
"""

from __future__ import annotations

import re
import shlex
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

_GRAPHQL_OP_RE: Final = re.compile(r"\bquery\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_PULL_KEY_RE: Final = re.compile(r"(?:^|[:/])(?:pull|files|commits|timeline)/(\d+)(?:$|\b)")
_ISSUE_KEY_RE: Final = re.compile(r"(?:^|[:/])issue/(\d+)(?:$|\b)")
_SAFE_HEADLINE_TOKEN_RE: Final = re.compile(r"^[A-Za-z0-9_@%+=:,./?&~-]+$")

_GH_FIELD_OPTIONS: Final = frozenset({"-f", "-F", "--field", "--raw-field"})
_GH_HEADER_OPTIONS: Final = frozenset({"-H", "--header"})
_GH_JQ_OPTIONS: Final = frozenset({"-q", "--jq"})
_GH_OTHER_VALUED_OPTIONS: Final = frozenset(
    {"--hostname", "-X", "--method", "-t", "--template", "--input", "--cache", "--preview"}
)

_GIT_VALUED_OPTIONS: Final = frozenset(
    {
        "--max-count",
        "--depth",
        "--deepen",
        "--shallow-since",
        "--shallow-exclude",
        "--format",
        "--pretty",
        "--since",
        "--until",
        "--after",
        "--before",
        "--author",
        "--committer",
        "--grep",
        "--filter",
        "--jobs",
        "-j",
        "--upload-pack",
        "--reference",
        "--branch",
        "-b",
        "-o",
        "--server-option",
        "--negotiation-tip",
        "-C",
        "-c",
        "--git-dir",
        "--work-tree",
    }
)
# Subcommands where ``-n`` takes a numeric count (as opposed to boolean ``--no-tags`` /
# ``--no-checkout`` / ``--no-query`` / ``--numbered`` in ``fetch``, ``clone``, ``remote``,
# and ``shortlog``).
_GIT_N_VALUED_SUBCOMMANDS: Final = frozenset({"log", "rev-list"})
# Strip any URL userinfo (including already-redacted ``[credentials]@``) before calling
# ``urllib.parse.urlsplit`` so bracketed tokens are never misparsed as IPv6 literals.
_URL_USERINFO_STRIP: Final = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]{0,31}://)[^/\s]+@")

# Plain domain descriptions for GraphQL query operations sent by built-in plugins.
_GRAPHQL_OPERATION_LABELS: Final[dict[str, str]] = {
    "VisiblePullCores": "Fetch pull request summaries",
    "PullCore": "Fetch pull request details",
    "Catalog": "List pull requests",
    "CatalogActivity": "Check pull request updates",
    "IssuesCatalog": "List issues",
    "IssuesCatalogActivity": "Check issue updates",
    "IssueEnrichment": "Fetch issue details",
    "MetabrowserPullTimeline": "Fetch pull request timeline",
    "MetabrowserIssueTimeline": "Fetch issue timeline",
    "PullStatus": "Fetch pull request checks",
    "PullStatuses": "Fetch pull request checks",
    "RepoPulseMeta": "Fetch repository metadata",
    "ContributorCommitProfiles": "Fetch contributor commit profiles",
    "ContributorUserProfiles": "Fetch contributor profiles",
}

# Plain domain descriptions for internal background job names, exact match first.
_JOB_EXACT_LABELS: Final[dict[str, str]] = {
    "pull_cores._prepare": "Prepare pull request summaries",
    "pull_cores.refresh_core": "Refresh pull request summary",
    "mirror_refresh.MirrorSession._pull_job": "Refresh pull request",
    "mirror_refresh.MirrorSession._refresh_job": "Sync repository mirror",
    "mirror_refresh.StoreSession._refresh_job": "Sync repository mirror",
    "mirror_refresh.MirrorSession._follow": "Follow mirror refresh",
    "mirror_refresh.StoreSession._follow": "Follow mirror refresh",
    "mirror_refresh.MirrorSession.observe": "Observe local repository refs",
    "mirror_refresh.StoreSession.observe": "Observe local repository refs",
    "checkout_store.CheckoutStore._acquire_job": "Sync repository store",
    "pull_files_refresh.refresh_files": "Refresh pull request files",
    "pull_list_route._run_refresh": "Refresh pull requests list",
    "issue_list_route._run_refresh": "Refresh issues list",
    "git.fetch_into_store": "Fetch refs into repository store",
    "git.pulse_prepare": "Build repository pulse index",
    "git_pulse.read": "Build repository pulse index",
    "git.history_prepare": "Prepare Git commit history",
    "file_ages.read": "Compute file ages",
    "comparison_cache.manifest": "Build diff file list",
    "repo.rediscover": "Rediscover Git repository",
}

# Prefix fallback for job modules whose inner coroutine names vary (e.g. `_job`, `_run`).
_JOB_PREFIX_LABELS: Final[tuple[tuple[str, str], ...]] = (
    ("pull_cores.", "Prepare pull request summaries"),
    ("pull_files_refresh.", "Refresh pull request files"),
    ("pull_commits_refresh.", "Refresh pull request commits"),
    ("pull_commits_route.", "Refresh pull request commits"),
    ("pull_list_refresh.", "Refresh pull requests list"),
    ("pull_list_route.", "Refresh pull requests list"),
    ("issue_list_refresh.", "Refresh issues list"),
    ("issue_list_route.", "Refresh issues list"),
    ("pull_timeline.", "Refresh pull request timeline"),
    ("issue_timeline.", "Refresh issue timeline"),
    ("pull_stacks.", "Refresh pull request stacks"),
    ("pull_stacks_route.", "Refresh pull request stacks"),
    ("pull_labels.", "Refresh repository labels"),
    ("pull_labels_route.", "Refresh repository labels"),
    ("pull_status_scan.", "Refresh pull request checks"),
    ("pull_status_read.", "Refresh pull request checks"),
    ("pull_prefetch.", "Prefetch pull requests"),
    ("activity.", "Refresh repository activity"),
    ("releases.", "Refresh repository releases"),
    ("repo_metadata.", "Refresh repository metadata"),
    ("contributors.", "Refresh repository contributors"),
    ("gh_status.", "Check GitHub CLI status"),
    ("issues.", "Refresh issue details"),
    ("issue_route.", "Refresh issue details"),
    ("pulls.", "Refresh pull request"),
    ("checkout.", "Prepare checkout diff"),
    ("markdown_projection_worker.", "Render Markdown diff"),
    ("mirror_refresh.", "Sync repository mirror"),
)


@dataclass(frozen=True, slots=True)
class RowSemantics:
    """Route-owned presentation fields attached to an event-log row."""

    cli: str | None = None
    command: str | None = None
    summary: str | None = None
    params: dict[str, Any] | None = None


def _headline_token(token: str) -> str:
    """Format *token* for a single-line human-scannable CLI headline without truncating."""

    if not token:
        return "''"
    if _SAFE_HEADLINE_TOKEN_RE.fullmatch(token):
        return token
    return shlex.quote(token)


def _program_and_args(name: str, raw_args: object) -> tuple[str, list[str]] | None:
    if not isinstance(raw_args, list):
        return None
    words = [arg for arg in raw_args if isinstance(arg, str)]  # pyright: ignore[reportUnknownVariableType]
    if not words:
        return None
    program = name.split(" ", 1)[0].strip()
    if not program:
        return None
    if words[0] == program:
        words = words[1:]
    return program, words


def format_full_command(program: str, args: Sequence[str]) -> str:
    """Complete, shell-quoted, untruncated CLI invocation for *program* and *args*."""

    tokens = [program, *args]
    return " ".join(shlex.quote(token) for token in tokens)


def describe_job(name: str, attrs: Mapping[str, Any] | None = None) -> str | None:
    """Plain domain-language summary for a background ``job`` span, or ``None``."""

    meta = attrs if attrs is not None else {}
    raw_key = meta.get("key")
    key = raw_key if isinstance(raw_key, str) else ""

    base = _JOB_EXACT_LABELS.get(name)
    if base is None:
        for prefix, label in _JOB_PREFIX_LABELS:
            if name.startswith(prefix):
                base = label
                break
    if base is None:
        return None

    pull_match = _PULL_KEY_RE.search(key)
    if pull_match is not None:
        number = pull_match.group(1)
        if base == "Refresh pull request":
            return f"Refresh pull request #{number}"
        if base == "Refresh pull request files":
            return f"Refresh pull request #{number} files"
        if base == "Refresh pull request commits":
            return f"Refresh pull request #{number} commits"
        if base == "Refresh pull request timeline":
            return f"Refresh pull request #{number} timeline"
        if base == "Refresh pull request summary":
            return f"Refresh pull request #{number} summary"
        if base == "Refresh pull request checks":
            return f"Refresh pull request #{number} checks"
    issue_match = _ISSUE_KEY_RE.search(key)
    if issue_match is not None:
        number = issue_match.group(1)
        if base == "Refresh issue details":
            return f"Refresh issue #{number}"
        if base == "Refresh issue timeline":
            return f"Refresh issue #{number} timeline"
    return base


def build_caller(
    ancestors: Sequence[tuple[str, str, Mapping[str, Any]]],
) -> dict[str, Any] | None:
    """Build structured ``caller`` context from outermost-to-innermost ancestor spans.

    Each ancestor is ``(kind, name, attrs)``. Extracts the nearest enclosing ``job``
    (with its human-readable label, job key, and network-slot ``queued_ms``) and nearest
    enclosing HTTP ``request``, so promoted CLI rows retain full internal provenance.
    """

    caller: dict[str, Any] = {}
    for kind, name, attrs in reversed(ancestors):
        if kind == "job" and "job" not in caller:
            caller["job"] = name
            label = describe_job(name, attrs)
            if label is not None:
                caller["job_label"] = label
            raw_key = attrs.get("key")
            if isinstance(raw_key, str) and raw_key:
                caller["job_key"] = raw_key
            queued = attrs.get("queued_ms")
            if isinstance(queued, int | float) and not isinstance(queued, bool) and queued > 0:
                caller["queued_ms"] = round(float(queued), 1)
        elif kind == "request" and "request" not in caller:
            caller["request"] = name
            query = attrs.get("query")
            if isinstance(query, str) and query:
                caller["request_query"] = query
    return caller or None


def _split_gh_option(arg: str) -> tuple[str, str | None]:
    """Split ``--opt=val`` or attached pflag short forms (``-Hval``, ``-f=val``)."""

    if arg.startswith("--") and "=" in arg:
        opt, _, val = arg.partition("=")
        return opt, val
    if arg.startswith(("-f=", "-F=", "-H=", "-q=", "-X=", "-t=")):
        return arg[:2], arg[3:]
    if arg.startswith(("-f", "-F")) and len(arg) > 2 and "=" in arg[2:]:
        return arg[:2], arg[2:]
    if arg.startswith("-H") and len(arg) > 2 and ":" in arg[2:]:
        return "-H", arg[2:]
    return arg, None


def _parse_gh_api(
    args: Sequence[str], caller: Mapping[str, Any] | None
) -> tuple[str, str, dict[str, Any]]:
    """Parse ``gh api ...`` into ``(cli_headline, summary, params)``."""

    hostname: str | None = None
    method: str | None = None
    include = False
    headers: dict[str, str] = {}
    fields: dict[str, str] = {}
    field_tokens: list[tuple[str, str]] = []
    query_doc: str | None = None
    jq_expr: str | None = None
    template_expr: str | None = None
    input_path: str | None = None
    positionals: list[str] = []
    extra_flags: list[str] = []

    is_graphql = False
    idx = 1  # args[0] == "api"
    while idx < len(args):
        raw = args[idx]
        opt, inline_val = _split_gh_option(raw)
        if opt in {"--include", "-i"}:
            include = True
            idx += 1
            continue
        if opt == "--hostname":
            val = (
                inline_val
                if inline_val is not None
                else (args[idx + 1] if idx + 1 < len(args) else "")
            )
            idx += 1 if inline_val is not None else 2
            hostname = val
            continue
        if opt in {"-X", "--method"}:
            val = (
                inline_val
                if inline_val is not None
                else (args[idx + 1] if idx + 1 < len(args) else "")
            )
            idx += 1 if inline_val is not None else 2
            method = val.upper() if val else None
            continue
        if opt in _GH_HEADER_OPTIONS:
            val = (
                inline_val
                if inline_val is not None
                else (args[idx + 1] if idx + 1 < len(args) else "")
            )
            idx += 1 if inline_val is not None else 2
            hname, colon, hval = val.partition(":")
            if colon:
                clean_name = hname.strip()
                clean_val = hval.strip()
                # Skip legacy placeholder-only values from pre-change logs without echoing `…`.
                if clean_val != "…":
                    headers[clean_name] = clean_val
            continue
        if opt in _GH_FIELD_OPTIONS:
            val = (
                inline_val
                if inline_val is not None
                else (args[idx + 1] if idx + 1 < len(args) else "")
            )
            idx += 1 if inline_val is not None else 2
            fname, eq, fval = val.partition("=")
            if eq:
                if fname == "query":
                    if fval != "…":
                        query_doc = fval
                elif fval != "…":
                    fields[fname] = fval
                    field_tokens.append((opt, val))
            continue
        if opt in _GH_JQ_OPTIONS:
            val = (
                inline_val
                if inline_val is not None
                else (args[idx + 1] if idx + 1 < len(args) else "")
            )
            idx += 1 if inline_val is not None else 2
            if val != "…":
                jq_expr = val
            continue
        if opt in {"-t", "--template"}:
            val = (
                inline_val
                if inline_val is not None
                else (args[idx + 1] if idx + 1 < len(args) else "")
            )
            idx += 1 if inline_val is not None else 2
            if val != "…":
                template_expr = val
            continue
        if opt == "--input":
            val = (
                inline_val
                if inline_val is not None
                else (args[idx + 1] if idx + 1 < len(args) else "")
            )
            idx += 1 if inline_val is not None else 2
            if val != "…":
                input_path = val
            continue
        if opt in _GH_OTHER_VALUED_OPTIONS:
            val = (
                inline_val
                if inline_val is not None
                else (args[idx + 1] if idx + 1 < len(args) else "")
            )
            idx += 1 if inline_val is not None else 2
            extra_flags.extend([opt, val])
            continue
        if raw.startswith("-"):
            extra_flags.append(raw)
            idx += 1
            continue
        if raw == "…":
            # Legacy trailing truncation marker from older log segments on disk.
            idx += 1
            continue
        positionals.append(raw)
        if len(positionals) == 1 and raw == "graphql":
            is_graphql = True
        idx += 1

    endpoint = positionals[0] if positionals else ""
    # Reconstruct headline in canonical order: `gh api [method] <endpoint> [jq/fields/flags]`.
    cli_parts: list[str] = ["gh", "api"]
    if hostname and hostname != "github.com":
        cli_parts.extend(["--hostname", _headline_token(hostname)])
    default_method = "POST" if is_graphql else "GET"
    if method and method != default_method:
        cli_parts.extend(["--method", method])
    if endpoint:
        cli_parts.append(_headline_token(endpoint))
    if jq_expr is not None:
        cli_parts.extend(["--jq", _headline_token(jq_expr)])
    if template_expr is not None:
        cli_parts.extend(["--template", _headline_token(template_expr)])
    if input_path is not None:
        cli_parts.extend(["--input", _headline_token(input_path)])
    for opt, val in field_tokens:
        cli_parts.extend([opt, _headline_token(val)])
    for flag in extra_flags:
        cli_parts.append(_headline_token(flag))
    for pos in positionals[1:]:
        cli_parts.append(_headline_token(pos))

    params: dict[str, Any] = {}
    if endpoint:
        params["endpoint"] = endpoint
    if method:
        params["method"] = method
    if hostname:
        params["hostname"] = hostname
    if headers:
        params["headers"] = headers
    if jq_expr is not None:
        params["jq"] = jq_expr
    if template_expr is not None:
        params["template"] = template_expr
    if input_path is not None:
        params["input"] = input_path
    if extra_flags:
        params["flags"] = extra_flags
    if include and not params:
        params["include"] = True

    if is_graphql:
        operation = _extract_graphql_operation(query_doc) if query_doc else None
        if operation is not None:
            params["operation"] = operation
        if fields:
            params["variables"] = fields
        if query_doc is not None:
            params["query"] = query_doc
        summary = _summarize_graphql(operation, fields, caller)
    else:
        if fields:
            params["fields"] = fields
        summary = _summarize_rest(endpoint, jq_expr=jq_expr)

    return " ".join(cli_parts), summary, params


def _extract_graphql_operation(query_doc: str) -> str | None:
    match = _GRAPHQL_OP_RE.search(query_doc)
    return match.group(1) if match is not None else None


def _summarize_graphql(
    operation: str | None,
    variables: Mapping[str, str],
    caller: Mapping[str, Any] | None,
) -> str:
    if operation is None:
        job_label = caller.get("job_label") if caller else None
        if isinstance(job_label, str) and job_label:
            return f"{job_label} (GraphQL)"
        return "GitHub GraphQL query"

    number = variables.get("number")
    has_cursor = bool(variables.get("cursor"))
    if operation == "VisiblePullCores":
        pr_vars = [v for k, v in variables.items() if re.fullmatch(r"p\d+", k)]
        if len(pr_vars) == 1:
            return f"Fetch pull request #{pr_vars[0]} summary ({operation})"
        if len(pr_vars) > 1:
            return f"Fetch {len(pr_vars)} pull request summaries ({operation})"
        return f"Fetch pull request summaries ({operation})"
    if operation == "PullCore" and number:
        return f"Fetch pull request #{number} details ({operation})"
    if operation == "IssueEnrichment" and number:
        return f"Fetch issue #{number} details ({operation})"
    if operation == "MetabrowserPullTimeline" and number:
        page = " page" if has_cursor else ""
        return f"Fetch pull request #{number} timeline{page} ({operation})"
    if operation == "MetabrowserIssueTimeline" and number:
        page = " page" if has_cursor else ""
        return f"Fetch issue #{number} timeline{page} ({operation})"
    if operation == "PullStatus" and number:
        return f"Fetch pull request #{number} checks ({operation})"
    if operation == "ContributorCommitProfiles":
        oid_count = sum(1 for k in variables if re.fullmatch(r"o\d+", k))
        if oid_count > 0:
            noun = "commit profile" if oid_count == 1 else "commit profiles"
            return f"Fetch {oid_count} contributor {noun} ({operation})"
    if operation == "ContributorUserProfiles":
        user_count = sum(1 for k in variables if re.fullmatch(r"l\d+", k))
        if user_count > 0:
            noun = "profile" if user_count == 1 else "profiles"
            return f"Fetch {user_count} contributor {noun} ({operation})"

    known = _GRAPHQL_OPERATION_LABELS.get(operation)
    if known is not None:
        return f"{known} ({operation})"
    return f"GraphQL query {operation}"


def _summarize_rest(endpoint: str, *, jq_expr: str | None) -> str:
    if not endpoint:
        return "GitHub REST API request"
    path_only, _, query_str = endpoint.partition("?")
    qs = urllib.parse.parse_qs(query_str) if query_str else {}
    page_values = qs.get("page")
    page_suffix = (
        f" (page {page_values[0]})"
        if page_values and page_values[0].isdigit() and int(page_values[0]) > 1
        else ""
    )

    if path_only == "user":
        return "Verify GitHub account"

    parts = [part for part in path_only.split("/") if part]
    if len(parts) >= 3 and parts[0] == "repos":
        rest = parts[3:]
        if not rest:
            if jq_expr and "size" in jq_expr:
                return "Check repository size"
            return "Fetch repository metadata"
        if rest[0] == "pulls":
            if len(rest) == 1:
                if qs.get("per_page") == ["1"]:
                    return "Check for pull request updates"
                return f"List pull requests{page_suffix}"
            number = rest[1]
            if len(rest) == 2:
                return f"Fetch pull request #{number}"
            sub = rest[2]
            if sub == "files":
                return f"Fetch pull request #{number} files{page_suffix}"
            if sub == "commits":
                return f"Fetch pull request #{number} commits{page_suffix}"
            if sub == "reviews":
                return f"Fetch pull request #{number} reviews{page_suffix}"
            if sub == "comments":
                return f"Fetch pull request #{number} review comments{page_suffix}"
            return f"Fetch pull request #{number} {sub}{page_suffix}"
        if rest[0] == "issues":
            if len(rest) == 1:
                if qs.get("per_page") == ["1"]:
                    return "Check for issue updates"
                return f"List issues{page_suffix}"
            number = rest[1]
            if len(rest) == 2:
                return f"Check issue or pull request #{number}"
            if rest[2] == "comments":
                return f"Fetch issue #{number} comments{page_suffix}"
            return f"Fetch issue #{number} {rest[2]}{page_suffix}"
        if rest[0] == "commits" and len(rest) >= 2:
            sha = rest[1][:7]
            if len(rest) == 2:
                return f"Fetch commit {sha}"
            if rest[2] == "status":
                return f"Fetch commit {sha} status"
            if rest[2] == "check-runs":
                return f"Fetch commit {sha} check runs"
            return f"Fetch commit {sha} {rest[2]}"
        resource_labels = {
            "activity": "Fetch repository activity",
            "events": "Fetch repository events",
            "releases": "Fetch repository releases",
            "labels": "Fetch repository labels",
            "stacks": "Fetch pull request stacks",
            "branches": "Fetch repository branches",
            "tags": "Fetch repository tags",
        }
        if rest[0] in resource_labels:
            return f"{resource_labels[rest[0]]}{page_suffix}"
        return f"GitHub API: {'/'.join(rest)}{page_suffix}"
    return f"GitHub API: {path_only}{page_suffix}"


_GH_NON_API_VALUED_OPTIONS: Final = frozenset(
    {"--hostname", "-h", "--json", "-R", "--repo", "-q", "--jq", "-t", "--template"}
)


def _parse_gh_other(args: Sequence[str]) -> tuple[str, str, dict[str, Any]]:
    """Parse non-``api`` ``gh`` commands (``gh auth status``, ``gh --version``, etc.)."""

    clean_args = [arg for arg in args if arg != "…"]
    cli = " ".join(["gh", *(_headline_token(arg) for arg in clean_args)])
    hostname: str | None = None
    flags: list[str] = []
    operands: list[str] = []
    subwords: list[str] = []
    idx = 0
    while idx < len(clean_args):
        raw = clean_args[idx]
        opt, inline_val = _split_gh_option(raw)
        if opt == "--hostname":
            val = (
                inline_val
                if inline_val is not None
                else (clean_args[idx + 1] if idx + 1 < len(clean_args) else "")
            )
            idx += 1 if inline_val is not None else 2
            if val:
                hostname = val
            continue
        if opt in _GH_NON_API_VALUED_OPTIONS:
            if inline_val is not None:
                flags.append(raw)
                idx += 1
            elif idx + 1 < len(clean_args):
                flags.extend([opt, clean_args[idx + 1]])
                idx += 2
            else:
                flags.append(opt)
                idx += 1
            continue
        if raw.startswith("-"):
            flags.append(raw)
            idx += 1
            continue
        if len(subwords) < 2 and not flags and hostname is None:
            subwords.append(raw)
        else:
            operands.append(raw)
        idx += 1

    subcommand = " ".join(subwords)
    params: dict[str, Any] = {}
    if subcommand:
        params["subcommand"] = subcommand
    if hostname:
        params["hostname"] = hostname
    if flags:
        params["flags"] = flags
    if operands:
        params["operands"] = operands

    if subwords == ["auth", "status"]:
        summary = "Check active GitHub CLI account"
    elif clean_args == ["--version"]:
        summary = "Check GitHub CLI version"
    elif subwords == ["stack"] and "--version" in flags:
        summary = "Check gh-stack extension version"
    elif subcommand:
        summary = f"Run GitHub CLI (gh {subcommand})"
    else:
        summary = "Run GitHub CLI"
    return cli, summary, params


def _describe_remote_target(operand: str) -> str:
    """Short human-friendly target name from a Git remote name or URL.

    Strips any URL userinfo (including already-redacted ``[credentials]@``) before calling
    ``urllib.parse.urlsplit`` and catches ``ValueError`` so malformed or bracketed URLs
    never abort view construction.
    """

    if "://" in operand:
        stripped = _URL_USERINFO_STRIP.sub(r"\1", operand, count=1)
        try:
            parsed = urllib.parse.urlsplit(stripped)
            host = parsed.hostname or ""
        except ValueError:
            return operand
        path = parsed.path.strip("/")
        if path.endswith(".git"):
            path = path[:-4]
        if host and path:
            return f"{host}/{path}"
        return host or operand
    return operand


def _parse_git(args: Sequence[str]) -> tuple[str, str, dict[str, Any]]:
    """Parse ``git <subcommand> ...`` into ``(cli_headline, summary, params)``."""

    clean_args = [arg for arg in args if arg != "…"]
    cli = " ".join(["git", *(_headline_token(arg) for arg in clean_args)])
    subcommand = clean_args[0] if clean_args and not clean_args[0].startswith("-") else ""
    rest = clean_args[1:] if subcommand else clean_args

    flags: list[str] = []
    operands: list[str] = []
    after_dashdash = False
    idx = 0
    while idx < len(rest):
        arg = rest[idx]
        if after_dashdash:
            operands.append(arg)
            idx += 1
            continue
        if arg == "--":
            after_dashdash = True
            idx += 1
            continue
        if arg.startswith("-"):
            flags.append(arg)
            takes_value = arg in _GIT_VALUED_OPTIONS or (
                arg == "-n"
                and (
                    subcommand in _GIT_N_VALUED_SUBCOMMANDS
                    or (idx + 1 < len(rest) and rest[idx + 1].isascii() and rest[idx + 1].isdigit())
                )
            )
            if takes_value and idx + 1 < len(rest):
                flags.append(rest[idx + 1])
                idx += 2
                continue
            idx += 1
            continue
        operands.append(arg)
        idx += 1

    params: dict[str, Any] = {}
    if subcommand:
        params["subcommand"] = subcommand
    if flags:
        params["flags"] = flags
    if operands:
        params["operands"] = operands

    target = _describe_remote_target(operands[0]) if operands else ""
    if subcommand == "fetch":
        summary = f"Fetch refs from {target}" if target else "Fetch remote refs"
    elif subcommand == "ls-remote":
        summary = f"List remote refs on {target}" if target else "List remote refs"
    elif subcommand == "clone":
        summary = f"Clone repository {target}" if target else "Clone Git repository"
    elif subcommand == "pull":
        summary = f"Pull from {target}" if target else "Pull from remote"
    elif subcommand == "push":
        summary = f"Push to {target}" if target else "Push to remote"
    elif subcommand == "remote":
        sub = operands[0] if operands else ""
        remote_target = operands[1] if len(operands) > 1 else ""
        if sub == "prune":
            summary = (
                f"Prune remote refs on {remote_target}" if remote_target else "Prune remote refs"
            )
        elif sub == "update":
            summary = "Update remote refs"
        elif sub == "show":
            summary = f"Inspect remote {remote_target}" if remote_target else "Inspect remote"
        else:
            summary = f"Inspect Git remote ({sub})" if sub else "Inspect Git remotes"
    elif subcommand == "diff-tree":
        summary = "Compare Git trees"
    elif subcommand == "diff":
        summary = "Compute Git diff"
    elif subcommand == "log":
        summary = "Read Git commit history"
    elif subcommand == "rev-list":
        summary = "Walk Git revision graph"
    elif subcommand == "rev-parse":
        summary = "Resolve Git reference"
    elif subcommand == "for-each-ref":
        summary = "List Git references"
    elif subcommand == "cat-file":
        summary = "Read Git object"
    elif subcommand == "ls-tree":
        summary = "List Git tree"
    elif subcommand == "merge-base":
        summary = "Find Git merge base"
    elif subcommand == "status":
        summary = "Check working tree status"
    elif subcommand == "last-modified":
        summary = "Compute file modification dates"
    elif subcommand == "update-ref":
        summary = "Update Git reference"
    elif subcommand:
        summary = f"Run Git (git {subcommand})"
    else:
        summary = "Run Git"
    return cli, summary, params


def _describe_probe(name: str, attrs: Mapping[str, Any]) -> str:
    verdict = attrs.get("verdict")
    target = attrs.get("target")
    label = (
        f"Connectivity check to {target}"
        if isinstance(target, str) and target
        else "Connectivity check"
    )
    if isinstance(verdict, str) and verdict:
        return f"{label} · {verdict.replace('_', ' ')}"
    if name.startswith("probe "):
        return f"Connectivity check to {name.removeprefix('probe ')}"
    return label


def _describe_connectivity(attrs: Mapping[str, Any]) -> str | None:
    before = attrs.get("from")
    after = attrs.get("to")
    cause = attrs.get("cause")
    if isinstance(before, str) and isinstance(after, str) and before and after:
        tail = f" ({cause.replace('_', ' ')})" if isinstance(cause, str) and cause else ""
        return f"Connection state: {before} → {after}{tail}"
    state = attrs.get("state")
    if isinstance(state, str) and state:
        return f"Connection state: {state.replace('_', ' ')}"
    return None


def describe_item(
    kind: str,
    name: str,
    attrs: Mapping[str, Any] | None = None,
    *,
    caller: Mapping[str, Any] | None = None,
) -> RowSemantics:
    """Compute CLI-first presentation fields and domain semantics for one event-log item."""

    meta = attrs if attrs is not None else {}
    if kind == "subprocess":
        parsed = _program_and_args(name, meta.get("args"))
        if parsed is not None:
            program, words = parsed
            clean_words = [word for word in words if word != "…"]
            command = format_full_command(program, clean_words) if clean_words else program
            if program == "gh":
                if clean_words and clean_words[0] == "api":
                    cli, summary, params = _parse_gh_api(clean_words, caller)
                else:
                    cli, summary, params = _parse_gh_other(clean_words)
            elif program == "git":
                cli, summary, params = _parse_git(clean_words)
            else:
                cli = " ".join([program, *(_headline_token(word) for word in clean_words)])
                summary = f"Run {name}"
                params = {"args": clean_words} if clean_words else {}
            return RowSemantics(
                cli=cli,
                command=command,
                summary=summary,
                params=params or None,
            )
        # Subprocess span recorded without an `args` list (e.g. minimal synthetic spans).
        if name.startswith("gh "):
            return RowSemantics(cli=name, summary="GitHub CLI call")
        if name.startswith("git "):
            return RowSemantics(cli=name, summary=f"Run Git ({name})")
        return RowSemantics()

    if kind == "job":
        return RowSemantics(summary=describe_job(name, meta))
    if kind == "probe":
        return RowSemantics(summary=_describe_probe(name, meta))
    if kind == "connectivity":
        return RowSemantics(summary=_describe_connectivity(meta))
    return RowSemantics()


__all__ = [
    "RowSemantics",
    "build_caller",
    "describe_item",
    "describe_job",
    "format_full_command",
]
