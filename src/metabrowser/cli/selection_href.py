"""The address a provider web URL's selection opens at, given its path in the tree.

Serving a URL computes it once the mirror has said where the URL's ref ends
(``cli/selection.py``, ``cli/git_pin_cli.py``); ``--present`` computes it without a
mirror (``cli/present.py``). It reads nothing, so ``--present`` imports it without the
acquisition and resolution modules the serving path loads.
"""

from __future__ import annotations

from metabrowser.cache.urls import RepositorySelection
from metabrowser.git.wire import encode_git_path_wire
from metabrowser.view_routes import (
    ISSUES_ROUTE,
    PULLS_ROUTE,
    VIEW_ROUTE_PREFIX,
    format_commit_href,
    format_issue_href,
    format_pull_href,
)


def selection_view_href(
    selection: RepositorySelection,
    path: tuple[bytes, ...],
    *,
    commit: str | None = None,
    pull_file: str = "",
) -> str:
    """The address a served URL selection opens at, with *path* its path in the tree.

    A file or folder opens at its `/view/` address. A file keeps the URL's `plain=1`
    and line anchor, either of which opens the file's Source view in the browser, where
    the anchor highlights its lines. A pull request opens at its page, `/pull/<n>`, on
    the tab the URL names, as `/pull/<n>/files` does, and on the Changes tab at
    *pull_file*, the changed file its anchor names once the provider has resolved it
    (`/pull/<n>/files/<path>`); without one, at the tab. An issue opens at `/issue/<n>`
    (preserving any validated `#issuecomment-<id>` fragment). Repository list URLs
    (`/issues`, `/pulls`) open at `/issues` and `/pulls`. A commit opens at its page,
    `/commit/<id>`, given *commit*, the full ID the mirror resolved the URL's to, which is
    what the commit route needs; without it, at the tree.
    """

    if selection.kind == "pull-request" and selection.pull_request is not None:
        file = pull_file if selection.pull_tab == "files" else ""
        href = format_pull_href(selection.pull_request, selection.pull_tab, file)
        if not selection.pull_tab and selection.comment_anchor:
            return f"{href}#{selection.comment_anchor}"
        return href
    if selection.kind == "issue" and selection.issue is not None:
        href = format_issue_href(selection.issue)
        return f"{href}#{selection.comment_anchor}" if selection.comment_anchor else href
    if selection.kind == "commit" and commit is not None:
        if selection.pull_request is not None:
            return format_pull_href(selection.pull_request, "commits", commit)
        return format_commit_href(commit)
    if selection.kind == "folder" and selection.is_root and selection.view:
        if selection.view == "issues":
            return ISSUES_ROUTE
        if selection.view == "pulls":
            return PULLS_ROUTE
        return f"{VIEW_ROUTE_PREFIX}#{selection.view}"
    if selection.kind not in {"folder", "file"} or not path:
        return VIEW_ROUTE_PREFIX
    href = VIEW_ROUTE_PREFIX + encode_git_path_wire(path)
    if selection.kind == "folder":
        href += "/"
    if selection.kind == "file" and selection.plain:
        href += "?plain=1"
    if selection.kind == "file" and selection.lines is not None:
        href += "#" + selection.lines.fragment()
    return href


__all__ = ["selection_view_href"]
