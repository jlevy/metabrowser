"""Text of a GitHub issue rendered as inert Markdown, strictly from the cached record.

``GET /api/plugin/github/issue-markdown?number=<n>&part=<part>`` renders one text of a
cached :class:`~.issue_record.IssueRecord` (``part=body`` or ``part=issue_comment/<id>``)
through :func:`~.pull_text_render.render_inert_markdown` in the server's Markdown child
under its deadline. Never runs ``gh`` or Git.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any, Final

from metabrowser import kpress_adapter
from metabrowser.builtin_plugins.github.issue_record import IssueRecord
from metabrowser.builtin_plugins.github.issue_route import IssueView, cached_issue_record
from metabrowser.builtin_plugins.github.pull_text_render import render_inert_markdown
from metabrowser.diff.markdown_projection_worker import InertRenderRefused

ISSUE_PART_PATTERN: Final = re.compile(r"^(?:body|issue_comment/[0-9]{1,20})$")


def issue_part_text(record: IssueRecord, part: str) -> str | None:
    """Return the raw text named by *part* in *record*, or ``None`` if absent."""

    if part == "body":
        return record.issue.body
    _, _, ident = part.partition("/")
    wanted = int(ident)
    return next((comment.body for comment in record.comments if comment.id == wanted), None)


async def render_issue_part(view: IssueView, part: str) -> tuple[int, dict[str, Any]]:
    """Render one issue text part as sanitized inert HTML offline."""

    if ISSUE_PART_PATTERN.fullmatch(part) is None:
        return 400, {"error": "name a part of the issue", "code": "invalid_part"}
    if view.repository is None:
        return 409, {"error": "this server serves no GitHub repository", "code": "not_github"}
    repository = view.repository
    number = view.number
    record, _dumped, revision = await asyncio.to_thread(
        cached_issue_record, repository.home, repository.slug, number
    )
    if not isinstance(record, IssueRecord):
        return 404, {"error": "This issue has not been loaded.", "code": record}
    found = issue_part_text(record, part)
    if found is None:
        return 404, {"error": "the record has no such part", "code": "unknown_part"}
    try:
        html = await render_inert_markdown(
            found,
            source_path=f"issue-{number}-{part.replace('/', '-')}.md",
            cache_scope=f"issue:{part}",
            link_base=record.issue.html_url,
            mark_path_relative=True,
        )
    except InertRenderRefused as refused:
        return refused.http_status, {**refused.payload(), "number": number, "part": part}
    except (kpress_adapter.KPressInvalidRequestError, kpress_adapter.KPressRenderError) as exc:
        return 422, {"error": f"the text could not be rendered: {exc}", "code": "render_failed"}
    return 200, {
        "number": number,
        "fetched_at": record.fetched_at,
        "record_revision": revision,
        "part": part,
        "html": html,
        "assets": await asyncio.to_thread(kpress_adapter.document_stylesheets),
    }


__all__ = ["ISSUE_PART_PATTERN", "issue_part_text", "render_issue_part"]
