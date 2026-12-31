"""A Markdown document whose front matter is not read shows why once, in a notice.

``tests/dom/markdown-frontmatter-error-session.js`` mounts the production Document view
over a trusted and an inert render of a note whose front matter does not parse; its
transcript is ``cli-ui-markdown-frontmatter-error.tryscript.md``. These check what
matters however the transcript is worded: one Frontmatter error notice with the
server's sentence for the reader, first in the document's preamble, never the parser's
reason the answer carries beside it, the Diagnostics disclosure listing the other
diagnostics only, and the text sent to render keeping the front matter as written.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from metabrowser.frontmatter_yaml import FRONTMATTER_ERROR_MESSAGE
from tests.required_tools import require_node

REPO_ROOT = Path(__file__).resolve().parent.parent
SESSION = Path(__file__).resolve().parent / "dom" / "markdown-frontmatter-error-session.js"


def _session() -> dict[str, Any]:
    result = subprocess.run(
        [require_node(), str(SESSION), str(REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, f"{SESSION.name} failed:\n{result.stdout}\n{result.stderr}"
    return json.loads(result.stdout)


def test_a_front_matter_error_is_one_notice_and_not_a_diagnostic_row() -> None:
    session = _session()
    for name in ("trusted", "inert", "inertOnlyFrontmatterError"):
        shown = session[name]
        assert shown["inProse"] is True, name
        assert shown["notices"] == 1, name
        notice = shown["children"][0]
        assert notice["notice"] == "Frontmatter error", name
        # KPress's own notice is an alert; the page's is a warning's status.
        assert notice["role"] == ("alert" if name == "trusted" else "status"), name
        assert notice["reason"] == FRONTMATTER_ERROR_MESSAGE, name
        assert shown["detailShown"] is False, name
        for child in shown["children"][1:]:
            assert child["startsClosed"] is True, name
            assert ["type", "frontmatter_error"] not in child["fields"], name
    diagnostics = session["trusted"]["children"][1]
    assert diagnostics["headers"] == ["Field", "Value"]
    assert diagnostics["fields"] == [
        ["type", "broken_anchor"],
        ["message", 'Link to #missing and text <b>anchor</b> & "quotes"'],
        ["severity", "warning"],
    ]
    assert len(session["inertOnlyFrontmatterError"]["children"]) == 1
    assert session["inertWithoutFrontmatterError"]["notices"] == 0
    assert session["inertWithoutFrontmatterError"]["children"][0]["fields"][-1] == [
        "message",
        "The document contains extra prose.",
    ]
    assert session["sentText"]["ordinaryUsesGet"] is True
    assert session["sentText"]["trustedHeadingAnchoredInDom"] is True
    assert session["sentText"]["inertHeadingAnchoredInDom"] is False
    assert session["sentText"]["wikiFrontMatterAsWritten"] is True
    assert session["sentText"]["wikiNoHeadingAnchorInSource"] is True
