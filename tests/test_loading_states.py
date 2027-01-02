"""Loading states are shapes, not sentences (AST + HTML template gate).

`docs/design-system.md` ("Loading States Are Shapes, Not Sentences" and "Refreshing
Content") requires quiet updates inside `--loading-state-delay`, breathing placeholders
for missing content (`createLoadingProgress("missing", ...)`), and either breathing
existing factual data (`.mb-refreshing`) or a delayed neutral spinner
(`createLoadingProgress("updating", ...)`) for updates — never raw progressive status
prose written onto the page. Visible words beside a spinner are allowed only for
measured numeric counts (e.g. `"~1,200 files scanned"`, `"34 of 120 checked"`).

This module enforces that rule across:
1. Every shipped browser script in `src/metabrowser/static/` and
   `src/metabrowser/builtin_plugins/` (excluding `vendor/`), parsed with the TypeScript
   compiler AST via `tests/dom/reader-message-literals.mjs`.
2. Shipped HTML templates (`src/metabrowser/templates/*.html`, any other shipped
   `src/metabrowser/**/*.html`, and HTML shell fragments in `src/metabrowser/server.py`).
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.required_tools import require_node

REPO_ROOT = Path(__file__).resolve().parent.parent
PACKAGE = REPO_ROOT / "src" / "metabrowser"
STATIC_DIR = PACKAGE / "static"
BUILTIN_PLUGINS_DIR = PACKAGE / "builtin_plugins"
TEMPLATES_DIR = PACKAGE / "templates"
SERVER_MODULE = PACKAGE / "server.py"
EXTRACTOR = REPO_ROOT / "tests" / "dom" / "reader-message-literals.mjs"

# Hang guard matching tests/test_reader_messages.py.
EXTRACT_TIMEOUT_S = 30

# Visible loading copy that predates the rule. Must remain completely empty: every site
# has been converted to shapes or breathing factual content.
KNOWN_VISIBLE_LOADING_TEXT: dict[str, int] = {}

_HTML_COMMENT = re.compile(r"<!--[\s\S]*?-->")
_SR_ONLY_ELEMENT = re.compile(
    r"""<([a-zA-Z0-9-]+)\b[^>]*\bclass\s*=\s*(?:"[^"]*\bsr-only\b[^"]*"|'[^']*\bsr-only\b[^']*')[^>]*>[\s\S]*?</\1>""",
    re.IGNORECASE,
)
_HTML_TAG = re.compile(r"<[!/]?[a-zA-Z][^>]*>")
_PARTIAL_OPEN_TAG_TAIL = re.compile(
    r"""^\s*(?:[a-zA-Z_:][\w:.-]*\s*=\s*(?:"[^"]*"|'[^']*')\s*)+/?>"""
)
# Template interpolation placeholder emitted by reader-message-literals.mjs; its inner
# ellipsis is syntax metadata rather than reader-visible punctuation.
_TEMPLATE_PLACEHOLDER = "${…}"

# Progressive loading/status verbs banned from visible UI text outside accessible names
# and factual measured counts.
_PROGRESSIVE_VERBS = (
    r"Loading|Refreshing|Fetching|Scanning|Updating|Syncing|Checking|Preparing|"
    r"Waiting|Retrieving|Reading|Listing|Searching|Opening|Indexing|Looking\s+for|Grouping"
)
_LOWER_PROGRESSIVE_VERBS = _PROGRESSIVE_VERBS.lower()

# Any progressive loading/status verb terminated by an ellipsis (`…` or `...`), anywhere
# in visible text (including mid-sentence or interpolated templates like `Fetching ${x}…`).
_ELLIPSIS_LOADING_TEXT = re.compile(
    rf"(?:^|[\s>])(?:{_PROGRESSIVE_VERBS}|Still\s+(?:{_LOWER_PROGRESSIVE_VERBS}))"
    r"\b[^.!?\n]*(?:…|\.\.\.)",
    re.IGNORECASE,
)

# Leading capitalized progressive loading/status phrases even without an ellipsis
# (e.g. `"Refreshing"`, `"Indexing"`, `"Loading pull requests"`, `"Checking active sessions"`,
# `"Refreshing elsewhere"`, `"Still scanning"`). Excludes non-loading grammatical sentences
# whose gerund subject takes an ordinary verb (`"Scanning continues."`, `"Waiting before …"`).
_LEADING_LOADING_TEXT = re.compile(
    r"^\s*(?:"
    r"(?:Loading|Refreshing|Fetching|Updating|Syncing|Checking|Preparing|"
    r"Retrieving|Reading|Listing|Searching|Opening|Indexing|Looking\s+for|Grouping)\b|"
    r"Scanning\b(?!\s+continues\b)|"
    r"Waiting(?:\s+(?:for|on)\b|\s*(?:…|\.\.\.)|\s*$)|"
    rf"Still\s+(?:{_LOWER_PROGRESSIVE_VERBS})\b"
    r")"
)

_HTML_FRAGMENT = re.compile(r"<[a-zA-Z][^>]*>")


@dataclass(frozen=True)
class LoadingFinding:
    path: str
    line: int
    text: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.text!r}"


def _shipped_scripts() -> list[Path]:
    scripts = sorted(
        path
        for pattern in ("*.js", "*.mjs")
        for path in STATIC_DIR.rglob(pattern)
        if "vendor" not in path.parts
    )
    scripts += sorted(
        path
        for pattern in ("*.js", "*.mjs")
        for path in BUILTIN_PLUGINS_DIR.rglob(pattern)
        if "vendor" not in path.parts
    )
    return scripts


def _shipped_html_templates() -> list[Path]:
    files: list[Path] = []
    if TEMPLATES_DIR.is_dir():
        files.extend(sorted(TEMPLATES_DIR.rglob("*.html")))
    for path in sorted(PACKAGE.rglob("*.html")):
        if "vendor" not in path.parts and path not in files:
            files.append(path)
    return files


def _extract_js_records(paths: Iterable[Path]) -> list[dict[str, object]]:
    path_list = [str(p) for p in paths]
    if not path_list:
        return []
    require_node()
    result = subprocess.run(
        ["node", str(EXTRACTOR), *path_list],
        capture_output=True,
        text=True,
        timeout=EXTRACT_TIMEOUT_S,
        check=False,
    )
    assert result.returncode == 0, f"extractor failed:\n{result.stderr}"
    return json.loads(result.stdout)


def _strip_nonvisual_html(raw: str) -> str:
    """Strip HTML comments, sr-only elements, and tags (including aria-label/placeholder/tip
    attributes), leaving only visible text content."""
    cleaned = raw.replace(_TEMPLATE_PLACEHOLDER, "${}")
    cleaned = _HTML_COMMENT.sub(" ", cleaned)
    cleaned = _SR_ONLY_ELEMENT.sub(" ", cleaned)
    cleaned = _HTML_TAG.sub("\n", cleaned)
    cleaned = _PARTIAL_OPEN_TAG_TAIL.sub(" ", cleaned)
    return cleaned


def _is_visible_loading_text(raw: str) -> bool:
    """Return True if *raw* contains visible progressive loading/status prose."""
    visible = _strip_nonvisual_html(raw)
    for segment in visible.splitlines():
        part = segment.strip()
        if not part:
            continue
        if _ELLIPSIS_LOADING_TEXT.search(part) or _LEADING_LOADING_TEXT.search(part):
            return True
    return False


def _visible_js_loading_hits(
    paths: Iterable[Path], *, base: Path = REPO_ROOT
) -> list[LoadingFinding]:
    findings: list[LoadingFinding] = []
    for record in _extract_js_records(paths):
        if record.get("context") != "text":
            continue
        if record.get("kind") not in ("string", "template"):
            continue
        if record.get("sink") == "accessible":
            continue
        text = str(record.get("text", ""))
        if _is_visible_loading_text(text):
            file_path = Path(str(record["file"]))
            rel = (
                str(file_path.relative_to(base))
                if file_path.is_relative_to(base)
                else str(file_path)
            )
            findings.append(LoadingFinding(rel, int(record["line"]), text))  # type: ignore[arg-type]
    return findings


def _visible_html_loading_hits(
    html: str, *, path_label: str = "<html-template>"
) -> list[LoadingFinding]:
    """Scan an HTML template or inline HTML document for visible loading text."""
    findings: list[LoadingFinding] = []
    cleaned = _HTML_COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), html)
    cleaned = _SR_ONLY_ELEMENT.sub(lambda m: "\n" * m.group(0).count("\n"), cleaned)
    cleaned = _HTML_TAG.sub(lambda m: "\n" * m.group(0).count("\n") + "\x00", cleaned)
    for lineno, line in enumerate(cleaned.splitlines(), start=1):
        for raw_segment in line.split("\x00"):
            part = raw_segment.strip()
            if not part:
                continue
            if _ELLIPSIS_LOADING_TEXT.search(part) or _LEADING_LOADING_TEXT.search(part):
                findings.append(LoadingFinding(path_label, lineno, part))
    return findings


def _server_html_loading_hits() -> list[LoadingFinding]:
    """Scan HTML shell/template strings authored inside `src/metabrowser/server.py`."""
    source = SERVER_MODULE.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(SERVER_MODULE))
    rel = str(SERVER_MODULE.relative_to(REPO_ROOT))
    findings: list[LoadingFinding] = []

    def _inspect_fragment(fragment: str, lineno: int) -> None:
        if not _HTML_FRAGMENT.search(fragment):
            return
        for hit in _visible_html_loading_hits(fragment, path_label=rel):
            findings.append(LoadingFinding(rel, lineno + hit.line - 1, hit.text))

    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            parts: list[str] = []
            for value in node.values:
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    parts.append(value.value)
                else:
                    parts.append("${}")
            _inspect_fragment("".join(parts), node.lineno)
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and _HTML_FRAGMENT.search(node.value)
        ):
            # JoinedStr constant children are already inspected as part of their parent f-string;
            # skip them here only if they have no tags of their own (which `_HTML_FRAGMENT` checks).
            # Standalone HTML constants (e.g. pending tab shells) are scanned cleanly here.
            _inspect_fragment(node.value, node.lineno)

    # Deduplicate findings at identical (path, line, text) if a constant appeared inside a JoinedStr.
    seen: set[tuple[str, int, str]] = set()
    unique: list[LoadingFinding] = []
    for item in findings:
        key = (item.path, item.line, item.text)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def _scan_js_snippet(tmp_path: Path, code: str) -> list[LoadingFinding]:
    probe = tmp_path / "probe.js"
    probe.write_text(code, encoding="utf-8")
    return _visible_js_loading_hits([probe], base=tmp_path)


def test_known_visible_loading_text_allowlist_is_empty() -> None:
    """Zero debt entries remain once every visible loading-text site is converted."""
    assert KNOWN_VISIBLE_LOADING_TEXT == {}


def test_accessible_names_and_factual_counts_pass_ast_gate(tmp_path: Path) -> None:
    """Non-visual accessible-name sinks and factual measured counts pass the AST gate."""
    allowed_snippets = [
        'const a = \'<div role="status" aria-label="Loading pull requests"></div>\';',
        'node.setAttribute("aria-label", "Refreshing pull requests");',
        'h("div", { role: "status", "aria-label": "Fetching issues…" });',
        "const b = '<span class=\"sr-only\">Loading pull requests…</span>';",
        'const sr = document.createElement("span"); sr.className = "sr-only"; sr.textContent = "Listing changed files…";',
        'mb.createLoadingProgress("missing", "Fetching issues");',
        'mb.createLoadingProgress("updating", `Updating to ${ref}`);',
        'mb.renderIndexProgress(el, { label: "Scanning files", count: null, unit: "file" });',
        'mb.createTallyProgress(el, { kind: "missing", label: "Scanning commits" });',
        'mb.createTallyProgress(el, { kind: "busy", label: "Graphing files", delayed: true });',
        'mb.mountInfiniteScrollSentinel(el, { label: "Loading more rows" });',
        'const op = { state: "working", text: "Fetching origin refs…" };',
        'chip.dataset.tipText = "Refreshing view";',
        'input.placeholder = "Searching…";',
        'h("input", { placeholder: "Searching…" });',
        'const countA = "~1,200 files scanned";',
        "const countB = `${done} of ${total} checked`;",
        "const countC = `~${n} pull requests fetched`;",
        'const countD = "18 of 50 records";',
        'const countE = "1,420 files searched · 38 matches";',
        'const helper = (label) => { el.setAttribute("aria-label", label); }; helper(`Loading ${name}`);',
    ]
    for code in allowed_snippets:
        hits = _scan_js_snippet(tmp_path, code)
        assert not hits, f"expected compliant snippet to pass, got {hits}: {code}"


@pytest.mark.parametrize(
    "code",
    [
        'status.textContent = "Refreshing…";',
        'status.textContent = "Refreshing";',
        "status.textContent = `Fetching ${name}…`;",
        'empty.textContent = "Checking…";',
        'h("span", {}, ["Loading pull requests"]);',
        'status.textContent = "Opening…";',
        "status.textContent = `Updating to ${ref}…`;",
        'status.textContent = "Grouping by file type…";',
        'status.textContent = "Still scanning this folder…";',
        'status.textContent = "Indexing";',
        'const msg = "Refreshing…"; status.textContent = msg;',
        'function paint(t) { status.textContent = t; } paint("Checking…");',
        'const op = { state: "paused", text: "Refreshing…" };',
        'el.innerHTML = "<span>Refreshing…</span>";',
        'const el = document.createElement("span"); el.className = "sr-only"; el.classList.remove("sr-only"); el.textContent = "Refreshing…";',
        'const el = document.createElement("span"); if (hidden) el.className = "sr-only"; else el.className = "visible"; el.textContent = "Refreshing…";',
        'const opts = { placeholder: "Loading items…" }; container.textContent = opts.placeholder;',
        'mb.createTallyProgress(el, { label: "Scanning commits", text: "Loading commits…" });',
    ],
)
def test_visible_loading_text_fails_ast_gate(tmp_path: Path, code: str) -> None:
    """Progressive status text in visible JS sinks fails the AST gate."""
    hits = _scan_js_snippet(tmp_path, code)
    assert hits, f"expected visible loading text to fail gate: {code}"


def test_html_template_gate_catches_visible_text_and_allows_accessible_names() -> None:
    """HTML template scanning rejects visible progressive status text and allows sr-only / aria-label."""
    assert _visible_html_loading_hits("<span>Refreshing…</span>")
    assert _visible_html_loading_hits('<span class="index-progress-text">Scanning…</span>')
    assert _visible_html_loading_hits('<p class="agents-empty">Checking…</p>')
    assert _visible_html_loading_hits("<div><span>Status:</span><span>Refreshing</span></div>")
    assert _visible_html_loading_hits("<h1>Files</h1><span>Loading pull requests</span>")

    assert not _visible_html_loading_hits('<span class="sr-only">Refreshing…</span>')
    assert not _visible_html_loading_hits('<div role="status" aria-label="Loading files"></div>')
    assert not _visible_html_loading_hits('<input type="search" placeholder="Searching…">')
    assert not _visible_html_loading_hits('<span data-tip-text="Refreshing view">Active</span>')
    assert not _visible_html_loading_hits("<!-- Scanning… --><span>~1,200 files scanned</span>")


def test_no_visible_loading_text_in_shipped_browser_code() -> None:
    """Shipped browser scripts and HTML templates contain zero visible loading prose."""
    findings = _visible_js_loading_hits(_shipped_scripts())
    for template in _shipped_html_templates():
        findings.extend(
            _visible_html_loading_hits(
                template.read_text(encoding="utf-8"),
                path_label=str(template.relative_to(REPO_ROOT)),
            )
        )
    findings.extend(_server_html_loading_hits())

    actual: dict[str, int] = {}
    for finding in findings:
        actual[finding.path] = actual.get(finding.path, 0) + 1

    unexpected = [
        str(finding)
        for finding in findings
        if actual[finding.path] > KNOWN_VISIBLE_LOADING_TEXT.get(finding.path, 0)
    ]
    assert not unexpected, (
        "visible loading/status text found; use createLoadingProgress, breathe existing "
        "factual content (.mb-refreshing), or show only a measured numeric count "
        "(see docs/design-system.md):\n  " + "\n  ".join(unexpected)
    )

    stale = {
        path: expected
        for path, expected in KNOWN_VISIBLE_LOADING_TEXT.items()
        if actual.get(path, 0) < expected
    }
    assert not stale, f"allowlist is stale, lower or remove these entries: {stale}"


def test_the_git_panel_is_free_of_visible_loading_text() -> None:
    """The panel this rule was written for stays converted."""
    panel = STATIC_DIR / "git-panel.js"
    assert not _visible_js_loading_hits([panel])


def test_create_tally_progress_and_format_index_progress_invariants() -> None:
    """`createTallyProgress` preserves its delayed wrapper and formats empty-verb and detail tallies."""
    require_node()
    script = """
const { FakeElement } = require("./tests/dom/pulls-test-dom.js");
const { createSdkSandbox } = require("./tests/dom/sdk-sandbox.js");
const doc = {
  documentElement: new FakeElement("html"),
  head: new FakeElement("head"),
  body: new FakeElement("body"),
  createElement: (tag) => new FakeElement(tag),
};
globalThis.document = doc;
const { metabrowser: mb } = createSdkSandbox({ document: doc });
const host = doc.createElement("div");
doc.body.append(host);
const tally = mb.createTallyProgress(host, { kind: "missing", label: "Scanning commits", doc });
const wrapper = tally.element;
const tier1 = {
  text: wrapper.textContent,
  ariaLabel: wrapper.getAttribute("aria-label"),
  delayed: wrapper.classList.contains("mb-delayed-loading"),
};
tally.update({ count: 0, total: 861, unit: "commit", showUnit: true, verb: "scanned" });
const zeroOfTotal = wrapper.textContent;
const sameWrapper = tally.element === wrapper && wrapper.parentNode === host && wrapper.classList.contains("mb-delayed-loading");
tally.update({ count: 18, total: 50, unit: "record", showUnit: true, verb: "" });
const emptyVerbTotal = wrapper.textContent;
tally.update({ count: 18, unit: "record", verb: "" });
const emptyVerbCount = wrapper.textContent;
tally.update({
  count: 1420,
  unit: "file",
  verb: "searched",
  detail: { count: 38, unit: "match", pluralUnit: "matches" },
});
const detailPlural = wrapper.textContent;
tally.update({
  count: 1420,
  unit: "file",
  verb: "searched",
  detail: { count: 1, unit: "match", pluralUnit: "matches" },
});
const detailSingular = wrapper.textContent;
tally.dispose();
process.stdout.write(JSON.stringify({
  tier1,
  sameWrapper,
  zeroOfTotal,
  emptyVerbTotal,
  emptyVerbCount,
  detailPlural,
  detailSingular,
  detachedAfterDispose: wrapper.parentNode === null,
}));
"""
    result = subprocess.run(
        ["node", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=EXTRACT_TIMEOUT_S,
        check=False,
    )
    assert result.returncode == 0, f"node failed:\n{result.stderr}"
    payload = json.loads(result.stdout)
    assert payload == {
        "tier1": {"text": "", "ariaLabel": "Scanning commits", "delayed": True},
        "sameWrapper": True,
        "zeroOfTotal": "0 of 861 commits scanned",
        "emptyVerbTotal": "18 of 50 records",
        "emptyVerbCount": "18 records",
        "detailPlural": "1,420 files searched · 38 matches",
        "detailSingular": "1,420 files searched · 1 match",
        "detachedAfterDispose": True,
    }
