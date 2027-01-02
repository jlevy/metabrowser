"""The ``--show`` mode: the four layers for one selection.

A selection travels route, kind, model, view. Three of those are data and need
no screen, so one command can answer "what would the browser do with this
path" -- which route it resolves to, what kind it classifies as, which views it
offers, and a summary of the model behind them.

This is the report for ``/api/file``, the route that decides the tabs a reader
sees for every selection.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import parse_qs, urlsplit, urlunsplit

import typer

from metabrowser.cli.asgi_client import (
    INDEX_READY_TIMEOUT_S,
    ApiResponse,
    InProcessClient,
    wait_for_index,
)
from metabrowser.cli.common import apply_log_level
from metabrowser.cli.plugin_paths import resolve_extra_plugin_dirs
from metabrowser.dotenv import load_dotenv_chain
from metabrowser.errors import CLIError
from metabrowser.inventory_engine.contract import (
    canonical_inventory_path,
)
from metabrowser.invisible_chars import display_segment
from metabrowser.normalize import NormalizeContext, normalize_payload
from metabrowser.objects.common import Reference, derive_pull_request_state
from metabrowser.view_routes import (
    COMMIT_ROUTE_PREFIX,
    ISSUE_ROUTE_PREFIX,
    PULL_ROUTE_PREFIX,
    STACK_ROUTE_PREFIX,
    TREE_ROUTE_PREFIX,
    VIEW_ROUTE_PREFIX,
    PullRoute,
    StackRoute,
    TreeRoute,
    decode_safe_commit_route,
    decode_safe_issue_route,
    decode_safe_pull_route,
    decode_safe_stack_route,
    decode_safe_view_path,
    decode_tree_route,
    format_commit_href,
    format_inventory_view_href,
    format_issue_href,
    format_issues_href,
    format_pull_href,
    format_pulls_href,
    format_stack_href,
    format_tree_href,
    parse_issues_selection,
    parse_pulls_selection,
)

if TYPE_CHECKING:
    from metabrowser.git.tree_source import GitPath

LOG = logging.getLogger(__name__)

# Model fields worth reporting per envelope type. Absent keys are skipped, so a
# type that grows a field reports it only once this list names it -- which
# keeps the summary a stated contract rather than whatever the envelope holds.
_MODEL_FIELDS: dict[str, tuple[str, ...]] = {
    "text": ("size", "content_bytes", "content_truncated"),
    "binary": ("size",),
    "folder": ("readme_path",),
}
_DEFAULT_MODEL_FIELDS: tuple[str, ...] = ("size",)

# A container entry names the file it lives inside, which is the whole point of
# the /view/<container>/<inner> address, so the report says both.
_CONTAINER_FIELDS: tuple[str, ...] = ("container", "container_inner")


async def _fetch(
    app: Any,
    route: str,
    params: Mapping[str, str],
    *,
    index_timeout_s: float,
    needs_index: bool,
) -> ApiResponse:

    async with InProcessClient(app, label="show", logger=LOG) as client:
        # A file envelope answers from disk; a folder envelope carries
        # inventory aggregates and reads "pending" until the scan finishes.
        # --show knows which it is asked for, so it waits only when it must.
        if needs_index:
            index = await wait_for_index(client, timeout_s=index_timeout_s)
            if not index.completed:
                typer.echo(f"index: incomplete: {index.detail}", err=True)
        return await client.get(route, params=params)


def _describe_views(views: Any) -> str:
    if not isinstance(views, list) or not views:
        return "none"
    rendered: list[str] = []
    for view in views:
        if not isinstance(view, dict):
            continue
        rendered.append(_describe_view(view))
    return ", ".join(rendered) if rendered else "none"


def _describe_view(view: Mapping[str, Any]) -> str:
    """Name a view with its default mark and its key, as Help writes it: uppercase."""
    notes = ["default"] if view.get("default") else []
    key = view.get("key")
    if isinstance(key, str):
        notes.append(f"key {key.upper()}")
    label = str(view.get("id", "?"))
    return f"{label} ({', '.join(notes)})" if notes else label


def _describe_model(payload: dict[str, Any]) -> str:
    envelope_type = str(payload.get("type", "unknown"))
    fields = _MODEL_FIELDS.get(envelope_type, _DEFAULT_MODEL_FIELDS)
    names = (*fields, *(name for name in _CONTAINER_FIELDS if name in payload))
    parts = [
        f"{'inner' if name == 'container_inner' else name}={payload[name]}"
        for name in names
        if name in payload
    ]
    detail = " ".join(parts) if parts else "no summary fields"
    return f"{envelope_type} envelope; {detail}"


def _describe_comparison(payload: dict[str, Any], inner: str) -> str:
    """Summarize a comparison envelope, which has its own shape."""

    resolved = payload.get("resolved")
    manifest = payload.get("manifest")
    parts: list[str] = []
    if isinstance(resolved, dict):
        for name in ("comparison_id", "kind", "base_policy"):
            if name in resolved:
                parts.append(f"{name}={resolved[name]}")
    if isinstance(manifest, dict):
        files = manifest.get("files")
        if isinstance(files, list):
            parts.append(f"files={len(files)}")
        if "truncated" in manifest:
            parts.append(f"truncated={manifest['truncated']}")
    if inner:
        parts.append(f"file={inner}")
    detail = " ".join(parts) if parts else "no summary fields"
    return f"comparison envelope; {detail}"


def _describe_pull(payload: dict[str, Any], tab: str) -> str:
    """Summarize the pull envelope the page renders: its state and what the record holds."""

    parts = [f"state={payload.get('state')}"]
    if payload.get("reason") is not None:
        parts.append(f"reason={payload['reason']}")
    record = payload.get("record")
    if isinstance(record, dict):
        pull = record.get("pull")
        if isinstance(pull, dict):
            parts.append(f"pull_state={_pull_display_state(pull)}")
        parts.append(f"fetched_at={record.get('fetched_at')}")
        parts.append(f"reader={record.get('reader')}")
        for name in ("issue_comments", "reviews", "review_comments"):
            items = record.get(name)
            parts.append(f"{name}={len(items) if isinstance(items, list) else 0}")
        parts.append(f"checks={_describe_checks(payload.get('checks'), pull)}")
        unavailable = record.get("unavailable")
        if isinstance(unavailable, dict) and unavailable:
            parts.append("unavailable=" + ",".join(sorted(str(key) for key in unavailable)))
    if tab == "checks":
        parts.extend(_describe_readiness(payload))
    parts.append(f"tab={tab or 'conversation'}")
    if tab == "files":
        parts.append(f"comparison_route={payload.get('comparison_route')}")
    return "pull envelope; " + " ".join(parts)


def _describe_checks(checks: object, pull: object) -> str:
    """The checks the Checks tab lists, by GitHub's bucket, as ``pass:2,pending:1``.

    They are the status's, beside the record: ``none`` when none are kept for the head the
    record names, ``0`` for a head with no checks, and ``+truncated`` when the list is short.
    """

    head = pull.get("head") if isinstance(pull, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    sha = head.get("sha") if isinstance(head, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not isinstance(checks, dict) or sha is None or checks.get("head") != sha:  # pyright: ignore[reportUnknownMemberType]
        return "none"
    items = checks.get("items")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    counts: dict[str, int] = {}
    for item in items if isinstance(items, list) else []:  # pyright: ignore[reportUnknownVariableType]
        if isinstance(item, dict):
            bucket = str(item.get("bucket"))  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
            counts[bucket] = counts.get(bucket, 0) + 1
    said = ",".join(f"{bucket}:{count}" for bucket, count in sorted(counts.items())) or "0"
    return said + ("+truncated" if checks.get("truncated") is True else "")  # pyright: ignore[reportUnknownMemberType]


def _describe_readiness(payload: dict[str, Any]) -> list[str]:
    """The verdict the Checks tab shows, and each requirement's status, in its order.

    ``readiness=none`` is a closed or merged pull request, or one not shown at all; a
    status read that failed is named, since the verdict is then an earlier read's, or
    ``checking``.
    """

    readiness = payload.get("readiness")
    if not isinstance(readiness, dict):
        parts = ["readiness=none"]
    else:
        parts = [f"readiness={readiness.get('verdict')}"]
        requirements = readiness.get("requirements")
        if isinstance(requirements, list) and requirements:
            parts.append(
                "requirements="
                + ",".join(
                    f"{row.get('kind')}:{row.get('status')}"
                    for row in requirements
                    if isinstance(row, dict)
                )
            )
    unavailable = payload.get("status_unavailable")
    if unavailable is not None:
        parts.append(f"status_unavailable={unavailable}")
    return parts


def _describe_stack(payload: dict[str, Any], tab: str, file: str) -> str:
    """Summarize the stack envelope the page renders: its state, members, and comparison."""

    parts = [f"state={payload.get('state')}"]
    if payload.get("reason") is not None:
        parts.append(f"reason={payload['reason']}")
    # The merge the page's header shows, the top member's head into the base.
    if payload.get("head_ref") is not None and payload.get("base_ref") is not None:
        parts.append(f"merge={payload['head_ref']}->{payload['base_ref']}")
    members = payload.get("members")
    if isinstance(members, list) and members:
        parts.append(
            "members="
            + ",".join(
                f"{member.get('number')}:{member.get('state')}"
                for member in members
                if isinstance(member, dict)
            )
        )
    for name in ("pending", "lacking"):
        named = payload.get(name)
        if isinstance(named, list) and named:
            parts.append(f"{name}=" + ",".join(str(number) for number in named))
    totals = payload.get("totals")
    if isinstance(totals, dict):
        parts.append(
            f"files={totals.get('files')} additions={totals.get('additions')}"
            f" deletions={totals.get('deletions')}"
        )
    files = payload.get("files")
    if isinstance(files, list) and isinstance(totals, dict):
        shared = sum(
            1 for entry in files if isinstance(entry, dict) and len(entry.get("layers") or []) > 1
        )
        parts.append(f"in_two_or_more_layers={shared}")
        if file:
            entry = next(
                (entry for entry in files if isinstance(entry, dict) and entry.get("path") == file),
                None,
            )
            layers = entry.get("layers") if isinstance(entry, dict) else None
            parts.append(
                f"file={file} "
                + (
                    "layers="
                    + ",".join(
                        f"{layer.get('place')}/{len(members) if isinstance(members, list) else '?'}"
                        f":#{layer.get('number')}"
                        for layer in layers
                        if isinstance(layer, dict)
                    )
                    if isinstance(layers, list)
                    else "not_in_stack"
                )
            )
    guide = payload.get("guide")
    carrier = guide.get("number") if isinstance(guide, dict) else None
    if carrier is not None:
        parts.append(f"guide=#{carrier}")
    # The tab the page shows (stack-page.js, `shownTab`): its own, or Guided Review for a
    # stack whose member carries its guide and Changes for one with none.
    shown = tab if tab in ("docs", "changes") else "guided" if carrier is not None else "changes"
    parts.append(f"tab={shown}")
    comparison = payload.get("comparison")
    if isinstance(comparison, dict):
        parts.append(f"comparison_route={comparison.get('route')}")
    return "stack envelope; " + " ".join(parts)


async def _pull_commits_of(app: Any, number: int, index_timeout_s: float) -> dict[str, Any] | None:
    """The cached commit list of a pull request, or ``None`` when unavailable. Offline-only."""

    response = await _fetch(
        app,
        "/api/plugin/github/pull-commits",
        {"number": str(number)},
        index_timeout_s=index_timeout_s,
        needs_index=False,
    )
    if response.incomplete or response.status_code != 200:
        return None
    try:
        payload = response.json()
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def _describe_pull_commits(commits: dict[str, Any] | None, sha: str = "") -> str:
    """Summarize the commit list (and optional selected commit) for ``--show``."""

    if commits is None:
        return f"commit={sha} commits=unavailable" if sha else "commits=unavailable"
    parts = [f"commits_state={commits.get('state')}"]
    if commits.get("commit_source") is not None:
        parts.append(f"commit_source={commits['commit_source']}")
    if isinstance(commits.get("total"), int):
        parts.append(f"commits_total={commits['total']}")
    if sha:
        parts.append(f"commit={sha}")
    return " ".join(parts)


async def _pull_files_of(app: Any, number: int, index_timeout_s: float) -> dict[str, Any] | None:
    """The cached list of a pull request's changed files, as the Pulls tab reads it, or
    ``None`` when the route does not answer one. Reads the cache and runs no ``gh``."""

    response = await _fetch(
        app,
        "/api/plugin/github/pull-files",
        {"number": str(number)},
        index_timeout_s=index_timeout_s,
        needs_index=False,
    )
    if response.incomplete or response.status_code != 200:
        return None
    try:
        payload = response.json()
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def _describe_pull_file(files: dict[str, Any] | None, file: str) -> str:
    """What the cached list of changed files says of the one file an address names.

    The path is the pull request's author's text, so it is printed through the display rule
    a pinned tree's names use, control and invisible characters as U+FFFD. It is never looked
    up on disk: the list is the only thing asked.
    """

    shown = "/".join(
        display_segment(segment.encode("utf-8", "surrogatepass")) for segment in file.split("/")
    )
    if files is None:
        return f"file={shown} file_list=unavailable"
    parts = [f"file={shown}", f"file_list={files.get('state')}"]
    if files.get("reason") is not None:
        parts.append(f"file_list_reason={files['reason']}")
    rows = files.get("rows")
    if files.get("listed_from") is not None and isinstance(rows, list):
        row = next(
            (row for row in rows if isinstance(row, dict) and row.get("path") == file),
            None,
        )
        parts.append("listed=no" if row is None else f"listed={row.get('status')}")
        parts.append(f"complete={files.get('complete')}")
    return " ".join(parts)


def _describe_pull_list(payload: dict[str, Any]) -> str:
    """Summarize the list envelope the tab renders: its state and its honest count."""

    parts = [f"state={payload.get('state')}", f"list={payload.get('list')}"]
    if payload.get("reason") is not None:
        parts.append(f"reason={payload['reason']}")
    for name in (
        "total",
        "repository_total",
        "catalog_fetched",
        "fetched",
        "complete",
        "truncated",
        "refreshing",
    ):
        parts.append(f"{name}={payload.get(name)}")
    if payload.get("reader") is not None:
        parts.append(f"reader={payload['reader']}")
        parts.append(f"fetched_at={payload.get('fetched_at')}")
    return "pull-request list envelope; " + " ".join(parts)


def _describe_issue(payload: dict[str, Any]) -> str:
    """Summarize one issue's envelope: its cache state and, when present, its headline."""

    parts = [f"state={payload.get('state')}"]
    if payload.get("reason") is not None:
        parts.append(f"reason={payload['reason']}")
    if payload.get("is_pull_request") is True:
        parts.append(f"redirect_to={payload.get('redirect_to')}")
    record = payload.get("record")
    if isinstance(record, dict):
        issue = record.get("issue")
        if isinstance(issue, dict):
            issue_state = issue.get("state")
            reason = issue.get("state_reason")
            if issue_state == "closed" and reason:
                parts.append(f"issue_state=closed ({reason})")
            elif issue_state:
                parts.append(f"issue_state={issue_state}")
        parts.append(f"fetched_at={record.get('fetched_at')}")
        parts.append(f"reader={record.get('reader')}")
        comments = record.get("comments")
        if isinstance(comments, list):
            parts.append(f"comments={len(comments)}")
    return "issue envelope; " + " ".join(parts)


def _describe_issue_list(payload: dict[str, Any]) -> str:
    """Summarize the issues list envelope the tab renders: its state and its honest count."""

    parts = [f"state={payload.get('state')}", f"list={payload.get('list')}"]
    if payload.get("reason") is not None:
        parts.append(f"reason={payload['reason']}")
    for name in (
        "has_issues_enabled",
        "total",
        "repository_total",
        "catalog_fetched",
        "fetched",
        "complete",
        "backfill_capped",
        "truncated",
        "refreshing",
    ):
        parts.append(f"{name}={payload.get(name)}")
    if payload.get("reader") is not None:
        parts.append(f"reader={payload['reader']}")
        parts.append(f"fetched_at={payload.get('fetched_at')}")
    return "issue list envelope; " + " ".join(parts)


def _pull_display_state(pull: dict[str, Any]) -> str:
    """The state badge GitHub shows: merged and draft before open and closed."""

    merged_at = pull.get("merged_at")
    return derive_pull_request_state(
        state=str(pull.get("state", "")),
        draft=bool(pull.get("draft")),
        merged=bool(pull.get("merged")),
        merged_at=merged_at if isinstance(merged_at, str) else None,
    )


def _refusal(display_path: str, response: ApiResponse) -> str:
    """Why *display_path* has no envelope to show, from the answer that refused it.

    A typed 503, such as an inventory that cannot be read now
    (`metabrowser.inventory_outcome`) or a query over its work bound, says so in its
    body's ``code`` and ``error``, which name what happened rather than the selection;
    the code is read from the body, so a typed answer this command does not know is
    reported the same way. Any other refusal is a selection the browser cannot open.
    """

    if response.status_code == 503:
        with suppress(ValueError):
            body = response.json()
            if isinstance(body, dict):
                fields = cast("dict[str, object]", body)
                code, error = fields.get("code"), fields.get("error")
                if isinstance(code, str) and isinstance(error, str):
                    return f"{display_path}: {code}: {error}"
    return f"{display_path} is not a selection the browser can open (HTTP {response.status_code})"


def _display_selection(path: str) -> str:
    """Return a terminal-safe spelling for one native or route selection."""

    try:
        path.encode("utf-8")
    except UnicodeEncodeError:
        # Command-line arguments on POSIX preserve undecodable bytes as
        # surrogates. The inventory spelling is printable ASCII at exactly
        # those positions and remains distinct from a literal percent name.
        return canonical_inventory_path(path)
    return path


def _encoded_route(path: str, display_path: str) -> bytes:
    """Encode a URL-shaped CLI selection or report its printable spelling."""

    try:
        return path.encode()
    except UnicodeEncodeError as exc:
        raise CLIError(f"{display_path} is not a route this grammar accepts") from exc


def _prepare_plugins(plugins_dir: list[Path] | None) -> None:
    extra_plugin_dirs = resolve_extra_plugin_dirs(plugins_dir)
    os.environ["METABROWSER_PLUGINS_DIRS"] = os.pathsep.join(
        str(plugin_dir) for plugin_dir in extra_plugin_dirs
    )


def display_git_path(selection: str) -> GitPath:
    """Read one pinned selection strictly as slash-separated display names.

    ``GitPath.from_display`` reads an all-``g1-`` spelling as the wire form.
    That is right for a route identity and wrong for a name a human typed,
    because a pinned tree may hold a file literally called ``g1-notes.md``.
    """

    from metabrowser.git.tree_source import GitPath, GitPathError

    parts = selection.split("/")
    if not (parts and all(part.startswith("g1-") for part in parts)):
        return GitPath.from_display(selection)
    path = GitPath.root()
    for part in parts:
        if "\\" in part or "\0" in part:
            raise GitPathError("GitPath display segments cannot contain NUL or '\\\\'")
        path = path.child(part.encode("utf-8", "surrogateescape"))
    return path


def git_wire_candidates(selection: str, *, from_route: bool) -> list[str]:
    """Wire identities to try for one pinned selection, best reading first.

    A typed selection is a path inside the pinned tree, so a leading `/` or `./`, a
    `.` segment, and a trailing `/` name the same entry they would under a served
    folder, and are dropped before either reading.

    A ``/view/`` address is already a wire identity, so it has exactly one
    reading and a tracked file whose name happens to look like a wire token
    cannot capture it. Anything else is a display name a human typed, so that
    reading comes first: ``g1-notes.md`` names the tracked file of that name,
    and ``g1-data/x.md`` would otherwise decode to an unrelated path. The wire
    reading stays as a fallback, because ``--show`` also accepts the identity a
    route carries and a container inner path exists only in that spelling.
    """

    from metabrowser.git.content_routes import split_git_container_wire
    from metabrowser.git.tree_source import GitPathError

    candidates: list[str] = []

    def _add(wire: str) -> None:
        if wire not in candidates:
            candidates.append(wire)

    if not from_route:
        selection = "/".join(part for part in selection.split("/") if part not in ("", "."))
        with suppress(GitPathError):
            _add(display_git_path(selection).to_wire())
    try:
        git_path, inner = split_git_container_wire(selection)
    except GitPathError:
        pass
    else:
        _add(f"{git_path.to_wire()}/{inner}" if inner else git_path.to_wire())
    return candidates


def _commit_object_id(payload: dict[str, Any], fallback: str) -> str:
    """Return the canonical full commit OID resolved by a comparison payload."""

    resolved = payload.get("resolved")
    right = resolved.get("right") if isinstance(resolved, dict) else None
    if (
        isinstance(right, dict)
        and right.get("kind") == "commit"
        and isinstance(right.get("id"), str)
        and right["id"]
    ):
        return right["id"]
    return fallback


def _emit_show(
    *,
    display_path: str,
    shown_route: str,
    obj: Reference | None,
    kind: str,
    views: Any,
    model: str,
    fmt: str,
) -> None:
    if fmt in ("json", "yaml"):
        from metabrowser.cli.core.output import format_structured

        payload = {
            "show": display_path,
            "route": shown_route,
            "object": {"type": obj.type, "id": obj.id} if obj is not None else None,
            "kind": kind,
            "views": views,
            "model": model,
        }
        typer.echo(format_structured(payload, "yaml" if fmt == "yaml" else "json"), color=False)
        return
    object_line = "none" if obj is None else (f"{obj.type} {obj.id}" if obj.id else obj.type)
    typer.echo(f"show: {display_path}")
    typer.echo(f"route: {shown_route}")
    typer.echo(f"object: {object_line}")
    typer.echo(f"kind: {kind}")
    typer.echo(f"views: {_describe_views(views)}")
    typer.echo(f"model: {model}")


async def ashow_active(
    *,
    path: str,
    fmt: str = "text",
    plugins_dir: list[Path] | None = None,
    log_level: str = "",
    index_timeout_s: float = INDEX_READY_TIMEOUT_S,
    normalize_root: Path,
    filesystem_root: Path | None,
    untrusted: bool = False,
    no_active_content: bool = False,
    allow_edits: bool = False,
) -> None:
    """Report one selection against the already-attached subject.

    This is a pin's entry point, which gets here before any server import, so the
    dotenv chain and the plugin directories are published here.
    """

    load_dotenv_chain()
    from metabrowser.capabilities import apply_capabilities

    apply_capabilities(
        untrusted=untrusted,
        no_active_content=no_active_content,
        allow_edits=allow_edits,
    )
    apply_log_level(log_level)
    _prepare_plugins(plugins_dir)
    await _ashow_prepared(
        path=path,
        fmt=fmt,
        index_timeout_s=index_timeout_s,
        normalize_root=normalize_root,
        filesystem_root=filesystem_root,
    )


async def _ashow_prepared(
    *,
    path: str,
    fmt: str,
    index_timeout_s: float,
    normalize_root: Path,
    filesystem_root: Path | None,
) -> None:
    """Report one selection once the environment and the plugin registry are set."""

    display_path = _display_selection(path)

    from metabrowser import server

    commit = None
    pull: PullRoute | None = None
    issue_number: int | None = None
    stack: StackRoute | None = None
    tree: TreeRoute | None = None
    tree_address = ""
    tree_entry = ""
    pull_list = parse_pulls_selection(path)
    issue_list = parse_issues_selection(path)
    native_selection: str | None = None
    git_wire: str | None = None
    git_candidates: list[str] = []
    if path.startswith(COMMIT_ROUTE_PREFIX):
        commit = decode_safe_commit_route(_encoded_route(path, display_path))
        if commit is None:
            raise CLIError(f"{display_path} is not a route this grammar accepts")
    elif path.startswith(PULL_ROUTE_PREFIX):
        pull = decode_safe_pull_route(_encoded_route(path, display_path))
        if pull is None:
            raise CLIError(f"{display_path} is not a route this grammar accepts")
    elif path.startswith(ISSUE_ROUTE_PREFIX):
        issue_number = decode_safe_issue_route(_encoded_route(path, display_path))
        if issue_number is None:
            raise CLIError(f"{display_path} is not a route this grammar accepts")
    elif path.startswith(STACK_ROUTE_PREFIX):
        stack = decode_safe_stack_route(_encoded_route(path, display_path))
        if stack is None:
            raise CLIError(f"{display_path} is not a route this grammar accepts")
    elif path.startswith(TREE_ROUTE_PREFIX):
        parts = urlsplit(path)
        tree = decode_tree_route(_encoded_route(parts.path, display_path))
        if tree is None:
            raise CLIError(f"{display_path} is not a route this grammar accepts")
        tree_address = urlunsplit(("", "", format_tree_href(tree), parts.query, parts.fragment))
        if entries := parse_qs(parts.query, keep_blank_values=True).get("_mb_entry"):
            if (
                len(entries) != 1
                or not tree.path
                or tree.source.kind == "worktree"
                or not entries[0]
            ):
                raise CLIError(f"{display_path} is not a route this grammar accepts")
            tree_entry = entries[0]

    if tree is not None:
        route, params = "/api/file", {"tree_view": format_tree_href(tree)}
        if tree_entry:
            from metabrowser.git.tree_source import GitPath

            params = {
                "_mb_source": format_tree_href(TreeRoute(tree.source)),
                "path": f"{GitPath.from_segments(*tree.path).to_wire()}/{tree_entry}",
            }
        needs_index = tree.source.kind == "worktree" and not tree.path
    elif commit is not None:
        revision, inner = commit
        params = {"revision": revision}
        if inner:
            params["file"] = inner
        route = "/api/plugin/diff/comparison"
        needs_index = False
    elif pull is not None:
        # The page renders the pull request's cached record, which the GitHub plugin's
        # pull route answers for any number; Files changed is the comparison it names.
        route, params = "/api/plugin/github/pull", {"number": str(pull.number)}
        needs_index = False
    elif issue_number is not None:
        route, params = "/api/plugin/github/issue", {"number": str(issue_number)}
        needs_index = False
    elif stack is not None:
        # The page renders the stack route's answer: its members, its comparison, and
        # each file's layers. Changes and Docs are that comparison's documents.
        route, params = "/api/plugin/github/stack", {"number": str(stack.number)}
        needs_index = False
    elif pull_list is not False:
        # The list's address: what the tab shows, from the cache alone, without its rows.
        route = "/api/plugin/github/pulls"
        params = {"limit": "0", **({} if pull_list is None else {"state": pull_list})}
        needs_index = False
    elif issue_list is not False:
        # The issues list's address: what the tab shows, from the cache alone, without its rows.
        route = "/api/plugin/github/issues"
        params = {"limit": "0", **({} if issue_list is None else {"state": issue_list})}
        needs_index = False
    elif filesystem_root is None:
        from metabrowser.git.content_routes import decode_git_view_path

        selection = path
        from_route = path.startswith(VIEW_ROUTE_PREFIX)
        if from_route:
            decoded = decode_git_view_path(_encoded_route(path, display_path))
            if decoded is None:
                raise CLIError(f"{display_path} is not a route this grammar accepts")
            selection = decoded
        git_candidates = git_wire_candidates(selection, from_route=from_route)
        if not git_candidates:
            raise CLIError(f"{display_path} is not a GitPath this pin accepts")
        git_wire = git_candidates[0]
        route, params = "/api/file", {"path": git_wire}
        needs_index = True
    else:
        native_selection = path
        if path.startswith(VIEW_ROUTE_PREFIX):
            decoded = decode_safe_view_path(_encoded_route(path, display_path))
            if decoded is None:
                raise CLIError(f"{display_path} is not a route this grammar accepts")
            native_selection = decoded
        # Command-line paths and decoded browser routes are native filesystem
        # spellings. `/api/file` speaks the canonical identity published by the
        # inventory, where a literal `%` is escaped as `%25` so percent-looking
        # siblings cannot alias each other.
        route, params = "/api/file", {"path": canonical_inventory_path(native_selection)}
        needs_index = (filesystem_root / native_selection).is_dir()

    response = await _fetch(
        server.app,
        route,
        params,
        index_timeout_s=index_timeout_s,
        needs_index=needs_index,
    )
    if git_wire is not None:
        # The display reading is what a human typed, so it answers first. A
        # selection that also reads as a wire identity falls back to that
        # reading only when the pin holds no such display name.
        for fallback in git_candidates[1:]:
            if response.status_code == 200 and not response.incomplete:
                break
            git_wire = fallback
            params = {"path": git_wire}
            response = await _fetch(
                server.app,
                route,
                params,
                index_timeout_s=index_timeout_s,
                needs_index=needs_index,
            )

    if response.incomplete:
        raise CLIError(f"{display_path} failed mid-response; the model below would be truncated")
    if response.status_code != 200:
        raise CLIError(_refusal(display_path, response))

    try:
        payload = response.json()
    except ValueError as exc:
        raise CLIError(f"{display_path} returned a non-JSON envelope") from exc
    if not isinstance(payload, dict):
        raise CLIError(f"{display_path} returned an unexpected envelope")

    ctx = NormalizeContext(root=normalize_root)
    payload = normalize_payload(payload, ctx)

    obj: Reference | None
    if tree is not None:
        shown_route = tree_address
        identity = payload.get("path", "")
        if not isinstance(identity, str):
            raise CLIError(f"{display_path} returned an unexpected path identity")
        obj = Reference(
            type="folder" if payload.get("type") == "folder" else "file",
            id="" if identity in ("", ".") else identity,
        )
        kind = str(payload.get("kind", "unknown"))
        views = payload.get("views")
        model = _describe_model(payload)
    elif commit is not None:
        revision, inner = commit
        shown_route = format_commit_href(revision, inner)
        obj = Reference(type="commit", id=_commit_object_id(payload, revision))
        kind = "comparison"
        # The same registry /api/file reads, so the views reported are the real
        # registered ones rather than a second list that could drift from them.
        views: Any = server._views_for_kind("diff")
        model = _describe_comparison(payload, inner)
    elif pull is not None:
        number, tab, file = pull
        shown_route = format_pull_href(number, tab, file)
        obj = Reference(type="pull-request", id=str(number))
        kind = "pull-request"
        views = server._views_for_kind(kind)
        model = _describe_pull(payload, tab)
        if tab == "commits":
            model += "; " + _describe_pull_commits(
                await _pull_commits_of(server.app, number, index_timeout_s), file
            )
        elif file:
            model += "; " + _describe_pull_file(
                await _pull_files_of(server.app, number, index_timeout_s), file
            )
    elif issue_number is not None:
        shown_route = format_issue_href(issue_number)
        obj = Reference(type="issue", id=str(issue_number))
        kind = "issue"
        views = server._views_for_kind(kind)
        model = _describe_issue(payload)
    elif stack is not None:
        number, tab, file = stack
        shown_route = format_stack_href(number, tab, file)
        obj = Reference(type="pull-stack", id=str(number))
        kind = "pull-stack"
        views = server._views_for_kind(kind)
        model = _describe_stack(payload, tab, file)
    elif pull_list is not False:
        shown_route = format_pulls_href(pull_list)
        obj = None
        kind = "pull-request-list"
        views = server._views_for_kind(kind)
        model = _describe_pull_list(payload)
    elif issue_list is not False:
        shown_route = format_issues_href(issue_list)
        obj = None
        kind = "issue-list"
        views = server._views_for_kind(kind)
        model = _describe_issue_list(payload)
    elif git_wire is not None:
        identity = payload.get("path", git_wire)
        if not isinstance(identity, str):
            raise CLIError(f"{display_path} returned an unexpected path identity")
        shown_route = f"{VIEW_ROUTE_PREFIX}{identity}" if identity else "/view/"
        obj = Reference(
            type="folder" if payload.get("type") == "folder" else "file",
            id="" if identity in ("", ".") else identity,
        )
        kind = str(payload.get("kind", "unknown"))
        views = payload.get("views")
        model = _describe_model(payload)
    else:
        identity = payload.get("path", params["path"])
        if not isinstance(identity, str):
            raise CLIError(f"{display_path} returned an unexpected path identity")
        try:
            shown_route = (
                format_inventory_view_href(identity) if identity not in ("", ".") else "/view/"
            )
        except (UnicodeEncodeError, ValueError) as exc:
            raise CLIError(f"{display_path} returned a non-canonical path identity") from exc
        obj = Reference(
            type="folder" if payload.get("type") == "folder" else "file",
            id="" if identity in ("", ".") else identity,
        )
        kind = str(payload.get("kind", "unknown"))
        views = payload.get("views")
        model = _describe_model(payload)

    _emit_show(
        display_path=display_path,
        shown_route=shown_route,
        obj=obj,
        kind=kind,
        views=views,
        model=model,
        fmt=fmt,
    )


def run_show(
    root: Path,
    *,
    path: str,
    fmt: str = "text",
    plugins_dir: list[Path] | None = None,
    startup_backends: list[Any] | None = None,
    log_level: str = "",
    index_timeout_s: float = INDEX_READY_TIMEOUT_S,
    untrusted: bool = False,
    no_active_content: bool = False,
    allow_edits: bool = False,
    revision: bool = False,
) -> None:
    """Report route, kind, views, and model summary for one filesystem selection.

    *revision* says the folder opens on a branch or tag of its checkout (``--ref``), so
    the selection is a path in that revision, named as a mirror's is, and not a file on
    disk.
    """

    resolved = root.expanduser().resolve()
    if not resolved.is_dir():
        raise CLIError(f"{resolved} is not a directory")
    # Plugin discovery runs once when `metabrowser.server` is imported, so the
    # dotenv chain and the plugin directories have to be published first or
    # `--plugins-dir` reaches an already-frozen registry and `--show` reports a
    # different kind than the route `--api` issues. They are published once: the
    # chain is read here and by the plugin-directory resolution, as in 0.11.0, and a
    # malformed `.env` is reported that many times and no more.
    load_dotenv_chain()
    apply_log_level(log_level)
    _prepare_plugins(plugins_dir)

    from metabrowser import server
    from metabrowser.capabilities import apply_capabilities

    server._set_root_dir(resolved)
    apply_capabilities(
        untrusted=untrusted,
        no_active_content=no_active_content,
        allow_edits=allow_edits,
    )
    server._BACKEND_MANAGER.set_startup_specs(startup_backends or ())
    try:
        asyncio.run(
            _ashow_prepared(
                path=path,
                fmt=fmt,
                index_timeout_s=index_timeout_s,
                normalize_root=resolved,
                filesystem_root=None if revision else resolved,
            )
        )
    finally:
        server._BACKEND_MANAGER.set_startup_specs(())
