"""Insert zero-width `<wbr>` wrap opportunities inside rendered Markdown table cells.

Under `word-break: normal; overflow-wrap: break-word; hyphens: none`, CSS auto table
layout preserves whole-word `min-content` widths so plain English words never break
mid-word during column-width negotiation. However, neither Blink nor WebKit treats
paths (`/`), `snake_case` (`_`), dotted identifiers (`.`), namespaces (`:` / `::`),
query strings (`?`, `&`, `=`), or long `camelCase` identifiers as natural line-break
opportunities (measured 2026-12-31 in HeadlessChrome and macOS WKWebView: a 52-char
path had `td` `min-content = 354px` in both engines, dropping to `98px` with `<wbr>`).

This postprocessor inserts `<wbr>` strictly inside `<th>` and `<td>` text nodes on
structured technical delimiters while leaving plain words, short tokens, decimal
numbers, short trailing file extensions, `<pre>` blocks, and math/diagram subtrees
untouched. `<wbr>` is an empty void element, so `textContent`, clipboard copy,
find-in-page, and screen readers observe the exact original text.
"""

from __future__ import annotations

import re
from html import escape
from html.parser import HTMLParser
from typing import Final

# Minimum length of a single whitespace-delimited token before technical-delimiter
# `<wbr>` breaks are inserted. Tokens shorter than 14 characters (`foo.py`, `src/app.js`,
# `roles.sans`, `0.92x`, `v0.20.0`, `mono_block`, `2026-12-31`) stay whole on one line.
MIN_BREAKABLE_TOKEN_LEN: Final[int] = 14

# Minimum length of an unsplit alphanumeric segment before internal `camelCase` /
# `PascalCase` transitions receive `<wbr>`. Keeps short identifiers (`parseTokens()`,
# `FontsetManifest`, `MetabrowserTooltip`) intact while breaking long compound names
# (`MarkdownReconciliationCoordinator`).
MIN_CAMEL_SEGMENT_LEN: Final[int] = 22

# Maximum trailing alphanumeric length after the final `.` in a filename-shaped token
# kept glued to its stem so extensions like `.py`, `.js`, `.css`, `.yml`, `.json`,
# `.toml`, `.html`, `.woff2`, `.sqlite` never orphan on a new line.
MAX_PRESERVED_EXTENSION_LEN: Final[int] = 6

# Maximum short host TLD length (`.com/`, `.org/`, `.dev/`, `.io/`) kept attached to
# its domain when a `/` immediately follows, so URLs break after `github.com/` rather
# than splitting `github.` / `com/`.
_MAX_PRESERVED_TLD_LEN: Final[int] = 4

# Minimum characters kept on each side of an underscore, colon, query, or camelCase
# break so tiny 1-2 character fragments (`a_b`, `x_0`, `=1`, `__init__`) are avoided.
MIN_SIDE_CHARS: Final[int] = 3

# Minimum characters kept on each side of a slash break (`/`, `\`), allowing short
# leading/trailing path segments like `src/` or `/v1` while preventing bare leading `/`.
MIN_SLASH_SIDE_CHARS: Final[int] = 2

_WS_SPLIT_RE: Final[re.Pattern[str]] = re.compile(r"(\s+)")
_TRAILING_EXT_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,5}[^A-Za-z0-9]*$")
_SKIP_TAGS: Final[frozenset[str]] = frozenset({"pre", "script", "style", "svg", "math"})
_RAW_TEXT_TAGS: Final[frozenset[str]] = frozenset({"script", "style"})
_SKIP_CLASSES: Final[frozenset[str]] = frozenset(
    {"kpress-math-render", "katex", "kpress-diagram", "kpress-diagram-source"}
)
_VOID_TAGS: Final[frozenset[str]] = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


def _is_alnum(ch: str) -> bool:
    return ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ("0" <= ch <= "9")


def _is_alpha(ch: str) -> bool:
    return ("a" <= ch <= "z") or ("A" <= ch <= "Z")


def _is_lower(ch: str) -> bool:
    return "a" <= ch <= "z"


def _is_upper(ch: str) -> bool:
    return "A" <= ch <= "Z"


def _split_camel_segment(segment: str) -> list[str]:
    """Split a long (`>= MIN_CAMEL_SEGMENT_LEN`) segment at internal camelCase boundaries."""
    n = len(segment)
    if n < MIN_CAMEL_SEGMENT_LEN:
        return [segment]
    pieces: list[str] = []
    start = 0
    for j in range(MIN_SIDE_CHARS, n - MIN_SIDE_CHARS + 1):
        ch = segment[j]
        if not _is_upper(ch):
            continue
        prev = segment[j - 1]
        boundary = _is_lower(prev) or (_is_upper(prev) and j + 1 < n and _is_lower(segment[j + 1]))
        if boundary and (j - start) >= MIN_SIDE_CHARS and (n - j) >= MIN_SIDE_CHARS:
            pieces.append(segment[start:j])
            start = j
    pieces.append(segment[start:])
    return pieces


def split_breakable_token(token: str) -> list[str]:
    """Return *token* split into segments separated by clean `<wbr>` opportunities.

    Returns `[token]` unchanged for plain words and tokens shorter than
    :data:`MIN_BREAKABLE_TOKEN_LEN`.
    """
    n = len(token)
    if n < MIN_BREAKABLE_TOKEN_LEN:
        return [token]

    breaks: list[int] = []
    last_break = 0

    for i, ch in enumerate(token):
        after = i + 1
        rem = n - after
        if rem < MIN_SLASH_SIDE_CHARS:
            break

        if ch in "/\\":
            # Keep `://` together and break after the final slash; avoid orphaning a bare leading `/`.
            if token[after] in "/\\":
                continue
            if i < MIN_SLASH_SIDE_CHARS:
                continue
            if (after - last_break) < MIN_SLASH_SIDE_CHARS:
                continue
            # Avoid orphaning a tiny final segment (`/v1`, `/7`, `/x.`) when no later slash exists.
            tail = token[after:]
            if rem < MIN_SIDE_CHARS and "/" not in tail and "\\" not in tail:
                continue
            # Require at least one alphanumeric char in the remainder so trailing `/` + `)` stays glued.
            if not any(_is_alnum(c) for c in tail):
                continue
            breaks.append(after)
            last_break = after
            continue

        if ch == "_":
            if (
                i >= MIN_SIDE_CHARS
                and rem >= MIN_SIDE_CHARS
                and (after - last_break) >= MIN_SIDE_CHARS
                and _is_alnum(token[i - 1])
                and _is_alnum(token[after])
            ):
                breaks.append(after)
                last_break = after
            continue

        if ch == ".":
            if (
                i >= MIN_SIDE_CHARS
                and rem >= MIN_SIDE_CHARS
                and (after - last_break) >= MIN_SIDE_CHARS
                and _is_alnum(token[i - 1])
                and _is_alnum(token[after])
                and (_is_alpha(token[i - 1]) or _is_alpha(token[after]))
            ):
                tail = token[after:]
                # Keep short final file extensions (.py, .js, .css, .yml, .json, .woff2, .sqlite) attached.
                if (
                    "." not in tail
                    and "/" not in tail
                    and "\\" not in tail
                    and _TRAILING_EXT_RE.fullmatch(tail) is not None
                ):
                    alnum_tail = "".join(c for c in tail if _is_alnum(c))
                    if len(alnum_tail) <= MAX_PRESERVED_EXTENSION_LEN:
                        continue
                # Keep short URL TLDs (`github.com/`, `docs.python.org/`) glued before the path slash.
                slash_pos = tail.find("/")
                if 0 < slash_pos <= _MAX_PRESERVED_TLD_LEN:
                    tld = tail[:slash_pos]
                    if tld.isalpha():
                        continue
                breaks.append(after)
                last_break = after
            continue

        if ch == ":":
            # Break after the second colon of `::`, never inside `://`.
            if token[after] in ":/\\":
                continue
            if (
                i >= MIN_SIDE_CHARS
                and rem >= MIN_SIDE_CHARS
                and (after - last_break) >= MIN_SIDE_CHARS
                and (_is_alnum(token[i - 1]) or token[i - 1] == ":")
                and (_is_alnum(token[after]) or token[after] == "_")
            ):
                breaks.append(after)
                last_break = after
            continue

        if (
            ch in "?&="
            and i >= MIN_SIDE_CHARS
            and rem >= MIN_SIDE_CHARS
            and (after - last_break) >= MIN_SIDE_CHARS
        ):
            breaks.append(after)
            last_break = after

    raw_segments: list[str] = []
    pos = 0
    for b in breaks:
        raw_segments.append(token[pos:b])
        pos = b
    raw_segments.append(token[pos:])

    # Apply camelCase splitting only to still-long segments (`>= MIN_CAMEL_SEGMENT_LEN`).
    final_segments: list[str] = []
    for seg in raw_segments:
        final_segments.extend(_split_camel_segment(seg))
    return final_segments


def _format_cell_text(text: str) -> str:
    if len(text) < MIN_BREAKABLE_TOKEN_LEN:
        return escape(text, quote=False)
    out: list[str] = []
    for part in _WS_SPLIT_RE.split(text):
        if not part:
            continue
        if part[0].isspace() or len(part) < MIN_BREAKABLE_TOKEN_LEN:
            out.append(escape(part, quote=False))
            continue
        segments = split_breakable_token(part)
        if len(segments) == 1:
            out.append(escape(part, quote=False))
        else:
            out.append("<wbr>".join(escape(seg, quote=False) for seg in segments))
    return "".join(out)


def _has_skip_class(attrs: list[tuple[str, str | None]]) -> bool:
    for name, value in attrs:
        if name.lower() == "class" and value and any(cls in _SKIP_CLASSES for cls in value.split()):
            return True
    return False


class _TableBreakInserter(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._cell_depth = 0
        self._skip_stack: list[bool] = []
        self._skip_depth = 0
        self._raw_text_stack: list[bool] = []
        self._raw_text_depth = 0
        self._text_buf: list[str] = []

    def flush_text(self) -> None:
        if not self._text_buf:
            return
        combined = "".join(self._text_buf)
        self._text_buf.clear()
        if self._raw_text_depth > 0:
            self.parts.append(combined)
        elif self._cell_depth > 0 and self._skip_depth == 0:
            self.parts.append(_format_cell_text(combined))
        else:
            self.parts.append(escape(combined, quote=False))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.flush_text()
        low = tag.lower()
        raw = self.get_starttag_text()
        if raw is not None:
            self.parts.append(raw)
        if low in _VOID_TAGS:
            return
        skip = low in _SKIP_TAGS or _has_skip_class(attrs)
        self._skip_stack.append(skip)
        if skip:
            self._skip_depth += 1
        raw_text = low in _RAW_TEXT_TAGS
        self._raw_text_stack.append(raw_text)
        if raw_text:
            self._raw_text_depth += 1
        if low in {"td", "th"}:
            self._cell_depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.flush_text()
        raw = self.get_starttag_text()
        if raw is not None:
            self.parts.append(raw)

    def handle_endtag(self, tag: str) -> None:
        self.flush_text()
        low = tag.lower()
        self.parts.append(f"</{tag}>")
        if low in _VOID_TAGS:
            return
        if low in {"td", "th"} and self._cell_depth > 0:
            self._cell_depth -= 1
        if self._raw_text_stack and self._raw_text_stack.pop():
            self._raw_text_depth = max(0, self._raw_text_depth - 1)
        if self._skip_stack and self._skip_stack.pop():
            self._skip_depth = max(0, self._skip_depth - 1)

    def handle_data(self, data: str) -> None:
        self._text_buf.append(data)

    def handle_comment(self, data: str) -> None:
        self.flush_text()
        self.parts.append(f"<!--{data}-->")

    def handle_decl(self, decl: str) -> None:
        self.flush_text()
        self.parts.append(f"<!{decl}>")

    def handle_pi(self, data: str) -> None:
        self.flush_text()
        self.parts.append(f"<?{data}>")


def split_breakable_url(text: str) -> list[str]:
    """Split a URL, filesystem path, or slashed ref into segments for `<wbr>` wrapping.

    Mirrors ``MetabrowserFormatters.breakableUrlParts`` in ``static/formatters.js``:
    breaks cleanly after ``/`` or ``\\`` (keeping consecutive slashes such as ``://``
    together and never orphaning a leading or trailing slash) and before ``?``, ``&``,
    or ``#``, preserving exact characters when concatenated.
    """
    if not text:
        return []
    parts: list[str] = []
    start = 0
    length = len(text)
    seen_non_slash = False
    for i, ch in enumerate(text):
        if ch in "?&#" and i > start and i + 1 < length:
            parts.append(text[start:i])
            start = i
            seen_non_slash = True
            continue
        if ch in "/\\":
            if not seen_non_slash or i + 1 >= length or text[i + 1] in "/\\":
                continue
            parts.append(text[start : i + 1])
            start = i + 1
            continue
        seen_non_slash = True
    if start < length:
        parts.append(text[start:])
    return parts


def format_breakable_url_html(text: str) -> str:
    """Return HTML-escaped *text* with zero-width `<wbr>` opportunities at URL/path delimiters."""
    parts = split_breakable_url(text)
    if not parts:
        return ""
    return "<wbr>".join(escape(part, quote=True) for part in parts)


def insert_table_cell_breaks(html: str) -> str:
    """Return *html* with `<wbr>` opportunities inserted inside `<th>`/`<td>` technical tokens."""
    if not html:
        return html
    lower = html.lower()
    if "<td" not in lower and "<th" not in lower:
        return html
    parser = _TableBreakInserter()
    parser.feed(html)
    parser.close()
    parser.flush_text()
    return "".join(parser.parts)


__all__ = [
    "MAX_PRESERVED_EXTENSION_LEN",
    "MIN_BREAKABLE_TOKEN_LEN",
    "MIN_CAMEL_SEGMENT_LEN",
    "MIN_SIDE_CHARS",
    "MIN_SLASH_SIDE_CHARS",
    "format_breakable_url_html",
    "insert_table_cell_breaks",
    "split_breakable_token",
    "split_breakable_url",
]
