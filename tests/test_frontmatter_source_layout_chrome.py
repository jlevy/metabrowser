"""Measure front matter Source sizing and scrolling in the served shell."""

from __future__ import annotations

import os
import socket
import sys
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).parent / "dom" / "frontmatter-source-layout-chrome.mjs"
# One served shell and one Chrome, with short, wide, and tall document navigation.
# Match the existing structured-initial-expansion session's cold-start allowance.
SESSION_TIMEOUT_S = 100
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_frontmatter_source_fits_and_scrolls_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    root = tmp_path / "served"
    root.mkdir()
    sources = {
        "small": 'title: "Small form"\r\n\r\nenabled: true\r\ncount: 3\r\n\r\n',
        "wide": 'title: "' + "unbroken" * 100 + '"\r\nenabled: true\r\n',
        "tall": "".join(f'field_{index:02}: "value {index}"\r\n' for index in range(80)),
    }
    body = (
        "# Form\n\n"
        + "A paragraph remains within the available document width. " * 30
        + "\n\n```text\nA regular code block.\n```\n\n"
        + '```json\n\n{"title": "'
        + "unbroken" * 100
        + '"}\n```\n'
    )
    for name, source in sources.items():
        (root / f"{name}.form.md").write_bytes(("---\r\n" + source + "---\r\n" + body).encode())
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    result = run_in_own_group(
        [
            require_node(),
            str(SESSION),
            str(Path(sys.executable).with_name("metab")),
            str(root),
            str(port),
            str(tmp_path / "state"),
        ],
        timeout_s=SESSION_TIMEOUT_S,
        env={**os.environ, "CHROME_BIN": require_chrome(), "CHROME_PROFILES": str(chrome_profile)},
    )
    assert not result.timed_out, result.stderr
    assert result.returncode == 0, result.stderr or result.stdout
    assert result.stdout == "frontmatter Source layout in served Chrome: passed\n"
    if os.environ.get("FRONTMATTER_SOURCE_MEASURE") == "1":
        print(result.stderr, end="")
