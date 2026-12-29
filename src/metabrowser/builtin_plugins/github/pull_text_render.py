"""A text of a pull request rendered as inert HTML, in the server's Markdown child.

The pull-markdown route (:mod:`.pull_markdown`) renders the description and each comment
through :func:`render_text`, and the guided-review route (:mod:`.guided_review`) renders a
guide's notes, which are texts of the description, through it too. It imports neither
route's module, so each imports it at the top: the description's route imports the guide's
module for the description's introduction, and the guide's would otherwise import the
description's back.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from typing import Final

from metabrowser.diff.markdown_projection_worker import InertRender, shared_worker, text_identity

_GITHUB_LINK_BASE_RE: Final = re.compile(
    r"^https?://(?:www\.)?github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100})(?:/|$)",
    re.IGNORECASE,
)
_FENCE_OPEN_RE: Final = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")
_ATX_HEADING_RE: Final = re.compile(r"^[ ]{0,3}#{1,6}(?:[ \t]|$)")
_LINK_REF_DEF_RE: Final = re.compile(r"^[ ]{0,3}\[[^\]]+\]:(?:\s|$)")
_RAW_URL_START_RE: Final = re.compile(r"https?://|mailto:", re.IGNORECASE)
_REF_RE: Final = re.compile(
    r"(?:"
    r"(?<![A-Za-z0-9_./:\\-])(?P<cross_owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/"
    r"(?P<cross_repo>[A-Za-z0-9._-]{1,100})#(?P<cross_num>[1-9][0-9]{0,9})"
    r"|(?<![A-Za-z0-9_/\\-])(?P<gh_prefix>[Gg][Hh])-(?P<gh_num>[1-9][0-9]{0,9})"
    r"|(?<![A-Za-z0-9_&;#/\\])#(?P<local_num>[1-9][0-9]{0,9})"
    r")(?![A-Za-z0-9_])"
)
_HTML_SKIP_OPEN_RE: Final = re.compile(r"^<(a|code|pre|script|style)(?=[\s/>]|$)", re.IGNORECASE)
_HTML_SKIP_CLOSE_RE: Final = re.compile(r"^</(a|code|pre|script|style)\s*>", re.IGNORECASE)
# Upper bound on autolinks emitted per Markdown document so adversarial repeated `#1 `
# input cannot amplify serialized output unboundedly.
_MAX_AUTOLINKS: Final = 1000


def _github_repo_from_base(link_base: str) -> tuple[str, str] | None:
    match = _GITHUB_LINK_BASE_RE.match(link_base)
    if match is None:
        return None
    owner, repo = match.group(1), match.group(2)
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not repo or repo in {".", ".."}:
        return None
    return owner, repo


def _is_indented_code_line(stripped: str) -> bool:
    """Whether *stripped* starts with at least 4 columns of indentation before content."""
    cols = 0
    for ch in stripped:
        if ch == " ":
            cols += 1
        elif ch == "\t":
            cols += 4 - (cols % 4)
        else:
            return cols >= 4
        if cols >= 4:
            return True
    return False


def _scan_raw_url_end(segment: str, start: int) -> int:
    """Scan one raw URL starting at *start* in O(length), allowing balanced parentheses."""
    n = len(segment)
    i = start
    paren_depth = 0
    while i < n:
        ch = segment[i]
        if ch.isspace() or ch in "<>":
            break
        if ch == "(":
            paren_depth += 1
        elif ch == ")":
            if paren_depth == 0:
                break
            paren_depth -= 1
        i += 1
    return i


def _replace_refs_in_text(
    text: str, *, owner: str, repo: str, remaining_links: int
) -> tuple[str, int]:
    """Single left-to-right O(N) pass replacing GitHub references with Markdown links."""
    if remaining_links <= 0 or ("#" not in text and "gh-" not in text.lower()):
        return text, remaining_links
    out: list[str] = []
    pos = 0
    rem = remaining_links
    for match in _REF_RE.finditer(text):
        if rem <= 0:
            break
        if match.start() > pos:
            out.append(text[pos : match.start()])
        token = match.group(0)
        cross_repo = match.group("cross_repo")
        if cross_repo is not None:
            if cross_repo in {".", ".."}:
                out.append(token)
            else:
                target_owner = match.group("cross_owner")
                number = match.group("cross_num")
                out.append(
                    f"[{token}](https://github.com/{target_owner}/{cross_repo}/issues/{number})"
                )
                rem -= 1
        else:
            number = match.group("gh_num") or match.group("local_num")
            out.append(f"[{token}](https://github.com/{owner}/{repo}/issues/{number})")
            rem -= 1
        pos = match.end()
    if pos == 0:
        return text, rem
    if pos < len(text):
        out.append(text[pos:])
    return "".join(out), rem


def _autolink_plain_segment(
    segment: str, *, owner: str, repo: str, remaining_links: int
) -> tuple[str, int]:
    """Autolink GitHub references in plain prose *segment* in O(N), preserving raw URLs."""
    if remaining_links <= 0 or ("#" not in segment and "gh-" not in segment.lower()):
        return segment, remaining_links
    out: list[str] = []
    pos = 0
    n = len(segment)
    rem = remaining_links
    while pos < n:
        url_match = _RAW_URL_START_RE.search(segment, pos)
        if url_match is None:
            chunk, rem = _replace_refs_in_text(
                segment[pos:], owner=owner, repo=repo, remaining_links=rem
            )
            out.append(chunk)
            break
        if url_match.start() > pos:
            chunk, rem = _replace_refs_in_text(
                segment[pos : url_match.start()], owner=owner, repo=repo, remaining_links=rem
            )
            out.append(chunk)
        url_end = _scan_raw_url_end(segment, url_match.start())
        out.append(segment[url_match.start() : url_end])
        pos = url_end
    return "".join(out), rem


def _index_line_spans(line: str) -> tuple[dict[int, int], dict[int, int], dict[int, int]]:
    """Precompute inline code spans, ``[...]`` pairs, and ``(...)`` pairs in a single O(N) pass.

    Returns ``(code_spans, close_bracket, close_paren)`` mapping each opening index to its
    exclusive end (for code spans) or matching closing index (for brackets/parens).
    """
    n = len(line)
    # 1. Index backtick runs and match equal-length pairs in O(N) amortized time.
    code_spans: dict[int, int] = {}
    if "`" in line:
        runs: list[tuple[int, int]] = []
        i = 0
        while i < n:
            if line[i] == "\\" and i + 1 < n:
                i += 2
                continue
            if line[i] == "`":
                j = i + 1
                while j < n and line[j] == "`":
                    j += 1
                runs.append((i, j - i))
                i = j
            else:
                i += 1
        positions_by_len: dict[int, list[int]] = {}
        for start, length in runs:
            positions_by_len.setdefault(length, []).append(start)
        cursors: dict[int, int] = dict.fromkeys(positions_by_len, 0)
        consumed_until = 0
        for start, length in runs:
            if start < consumed_until:
                continue
            positions = positions_by_len[length]
            idx = cursors[length]
            while idx < len(positions) and positions[idx] <= start:
                idx += 1
            cursors[length] = idx
            if idx < len(positions):
                close_start = positions[idx]
                end = close_start + length
                code_spans[start] = end
                consumed_until = end
                cursors[length] = idx + 1

    # 2. Match `[` / `]` and `(` / `)` in one O(N) pass, skipping escapes and code spans.
    close_bracket: dict[int, int] = {}
    close_paren: dict[int, int] = {}
    if "[" in line:
        b_stack: list[int] = []
        p_stack: list[int] = []
        i = 0
        while i < n:
            end_code = code_spans.get(i)
            if end_code is not None:
                i = end_code
                continue
            ch = line[i]
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "[":
                b_stack.append(i)
            elif ch == "]" and b_stack:
                close_bracket[b_stack.pop()] = i
            elif ch == "(":
                p_stack.append(i)
            elif ch == ")" and p_stack:
                close_paren[p_stack.pop()] = i
            i += 1

    return code_spans, close_bracket, close_paren


def _autolink_inline_line(
    line: str,
    *,
    owner: str,
    repo: str,
    skip_tag: str | None,
    remaining_links: int,
) -> tuple[str, str | None, int]:
    """Autolink GitHub references in one non-code-block Markdown line in strict O(N) time.

    Skips backslash escapes, inline code spans, existing Markdown links (``[...](...)`` and
    ``[...][...]``), angle-bracket autolinks/tags, and multi-line HTML
    ``<a>``/``<code>``/``<pre>``/``<script>``/``<style>`` blocks.
    """
    has_tag_char = "<" in line
    if not has_tag_char and (
        skip_tag is not None
        or remaining_links <= 0
        or ("#" not in line and "gh-" not in line.lower())
    ):
        return line, skip_tag, remaining_links

    code_spans, close_bracket, close_paren = (
        _index_line_spans(line) if ("`" in line or "[" in line) else ({}, {}, {})
    )
    out: list[str] = []
    plain_start = 0
    i = 0
    n = len(line)
    rem = remaining_links
    no_more_gt = not has_tag_char

    def flush(end: int) -> None:
        nonlocal plain_start, rem
        if end > plain_start:
            chunk = line[plain_start:end]
            if skip_tag is not None or rem <= 0:
                out.append(chunk)
            else:
                rewritten, rem = _autolink_plain_segment(
                    chunk, owner=owner, repo=repo, remaining_links=rem
                )
                out.append(rewritten)
            plain_start = end

    while i < n:
        ch = line[i]
        # Backslash escape: flush prior prose and emit the escaped pair verbatim.
        if ch == "\\" and i + 1 < n:
            if skip_tag is None:
                flush(i)
                out.append(line[i : i + 2])
                plain_start = i + 2
            i += 2
            continue
        # Inline backtick code span (pre-matched in O(N)).
        if ch == "`" and skip_tag is None:
            end_code = code_spans.get(i)
            if end_code is not None:
                flush(i)
                out.append(line[i:end_code])
                plain_start = end_code
                i = end_code
                continue
            j = i + 1
            while j < n and line[j] == "`":
                j += 1
            i = j
            continue
        # Angle-bracket HTML tag or autolink `<...>`, bounded by `no_more_gt` frontier.
        if ch == "<" and not no_more_gt:
            close = line.find(">", i + 1)
            if close == -1:
                no_more_gt = True
            else:
                tag_text = line[i : close + 1]
                flush(i)
                out.append(tag_text)
                if skip_tag is None:
                    open_m = _HTML_SKIP_OPEN_RE.match(tag_text)
                    if open_m is not None and not tag_text.endswith("/>"):
                        skip_tag = open_m.group(1).lower()
                else:
                    close_m = _HTML_SKIP_CLOSE_RE.match(tag_text)
                    if close_m is not None and close_m.group(1).lower() == skip_tag:
                        skip_tag = None
                plain_start = close + 1
                i = close + 1
                continue
        # Existing Markdown link `[label](url)` or `[label][ref]` (O(1) bracket lookup).
        if ch == "[" and skip_tag is None:
            j = close_bracket.get(i)
            if j is not None and j + 1 < n:
                nxt = line[j + 1]
                k = (
                    close_paren.get(j + 1)
                    if nxt == "("
                    else close_bracket.get(j + 1)
                    if nxt == "["
                    else None
                )
                if k is not None:
                    flush(i)
                    end = k + 1
                    out.append(line[i:end])
                    plain_start = end
                    i = end
                    continue
        i += 1

    flush(n)
    return "".join(out), skip_tag, rem


def autolink_github_references(text: str, *, link_base: str) -> str:
    """Turn bare GitHub references (``#N``, ``GH-N``, ``gh-N``, ``owner/repo#N``) into links.

    Pure, deterministic, and strictly O(N) in ``len(text)`` so KPress renders standard
    ``<a>`` tags that pass :func:`~metabrowser.inert_html.harden` without widening the HTML
    allowlist. Fenced and 4-space indented code blocks, inline code spans, backslash-escaped
    tokens, link reference definitions, raw URLs (including parenthesized URLs), multi-line
    HTML ``<a>``/``<code>``/``<pre>`` blocks, and existing Markdown links are never rewritten.
    """
    if not text or ("#" not in text and "gh-" not in text.lower()):
        return text
    repo_id = _github_repo_from_base(link_base)
    if repo_id is None:
        return text
    owner, repo = repo_id
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    fence_char = ""
    fence_len = 0
    skip_tag: str | None = None
    at_block_boundary = True
    in_indented_code = False
    remaining_links = _MAX_AUTOLINKS

    for raw_line in lines:
        stripped = raw_line.rstrip("\r\n")
        if fence_char:
            out.append(raw_line)
            close_m = _FENCE_OPEN_RE.match(stripped)
            if (
                close_m is not None
                and close_m.group(1)[0] == fence_char
                and len(close_m.group(1)) >= fence_len
                and stripped[close_m.end() :].strip() == ""
            ):
                fence_char = ""
                fence_len = 0
                at_block_boundary = True
            continue
        if stripped.strip() == "":
            out.append(raw_line)
            at_block_boundary = True
            in_indented_code = False
            continue
        if skip_tag is None:
            if (at_block_boundary or in_indented_code) and _is_indented_code_line(stripped):
                out.append(raw_line)
                in_indented_code = True
                at_block_boundary = False
                continue
            in_indented_code = False
            open_m = _FENCE_OPEN_RE.match(stripped)
            if open_m is not None:
                marker = open_m.group(1)
                # CommonMark backtick info strings cannot contain backticks.
                if marker[0] == "~" or "`" not in stripped[open_m.end() :]:
                    fence_char = marker[0]
                    fence_len = len(marker)
                    at_block_boundary = False
                    out.append(raw_line)
                    continue
            if _LINK_REF_DEF_RE.match(stripped):
                out.append(raw_line)
                at_block_boundary = True
                continue
        rewritten, skip_tag, remaining_links = _autolink_inline_line(
            raw_line,
            owner=owner,
            repo=repo,
            skip_tag=skip_tag,
            remaining_links=remaining_links,
        )
        out.append(rewritten)
        at_block_boundary = skip_tag is None and _ATX_HEADING_RE.match(stripped) is not None
    return "".join(out)


async def render_inert_markdown(
    text: str,
    *,
    source_path: str,
    cache_scope: str,
    link_base: str,
    mark_path_relative: bool = True,
    autolink_references: bool = True,
) -> str:
    """Render untrusted Markdown *text* as inert HTML in the server's Markdown child.

    Runs KPress in sanitized mode followed by :func:`~metabrowser.inert_html.harden`
    against *link_base* under the worker's deadline, keyed strictly by
    ``(cache_scope, link_base, text)`` so reloads and unchanged refreshes share one
    render. Raises :class:`~metabrowser.diff.markdown_projection_worker.InertRenderRefused`,
    ``KPressInvalidRequestError``, and ``KPressRenderError``.
    """
    prepared = (
        await asyncio.to_thread(autolink_github_references, text, link_base=link_base)
        if autolink_references
        else text
    )
    key = hashlib.sha256(f"{cache_scope}\0{link_base}\0{prepared}".encode()).hexdigest()[:16]
    rendered = await shared_worker().render_inert(
        InertRender(
            source_text=prepared,
            source_path=source_path,
            identity=text_identity(prepared),
            kind="markdown",
            view="document",
            ext=".md",
            mtime_hash=key,
            size=len(prepared.encode()),
            include_toc="off",
            link_base=link_base,
            mark_path_relative=mark_path_relative,
        )
    )
    return str(rendered["html"])


async def render_text(text: str, *, number: int, part: str, link_base: str) -> str:
    """*text*, a text of pull request *number*, as inert HTML: KPress in its sanitized mode,
    then :func:`~metabrowser.inert_html.harden` against *link_base*, the pull request's page,
    in the Markdown child under its deadline.

    *part* names the text: a part ``PART_PATTERN`` in pull_markdown.py matches, or a guide's
    note, which renders as the description does (``guided_review.py``). Raises
    :class:`~metabrowser.diff.markdown_projection_worker.InertRenderRefused`, and KPress's
    ``KPressInvalidRequestError`` and ``KPressRenderError``.
    """
    # KPress caches a render by this key, and the Markdown child joins a request to one in
    # flight with the same key (`InertRender.flight_key`). A render is of the part's text
    # and the page its links resolve against alone, so the key is those and not when the
    # text was read: a page that asks again, a reload, a refresh that left the text as it
    # was, and the record that follows a core preview with its description unchanged all
    # reuse one render (mb-d59o).
    return await render_inert_markdown(
        text,
        source_path=f"pull-{number}-{part.replace('/', '-')}.md",
        cache_scope=part,
        link_base=link_base,
        mark_path_relative=True,
    )


__all__ = ["autolink_github_references", "render_inert_markdown", "render_text"]
