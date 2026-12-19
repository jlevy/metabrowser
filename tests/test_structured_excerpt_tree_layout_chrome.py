"""Measure front matter Tree sizing with the served shell and production renderer."""

from __future__ import annotations

import json
import os
import socket
import sys
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node
from tests.test_structured_initial_expansion_chrome import SESSION_TIMEOUT_S

SESSION = Path(__file__).parent / "dom" / "structured-excerpt-tree-layout-chrome.mjs"
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_frontmatter_tree_fits_its_rows_and_bounds_overflow_in_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    root = tmp_path / "served"
    root.mkdir()
    shapes = {
        "small": {
            "title": "Small front matter",
            "description": "Long selectable text " * 40 + "complete-value-end",
            "tags": ["one", "two"],
        },
        "nested": {"wide": list(range(2048)), "small": {"enabled": True}},
        **{
            f"flat-{count}": {f"field-{index}": index for index in range(count)}
            for count in (16, 31, 32, 64, 128, 2048)
        },
    }
    for name, value in shapes.items():
        (root / f"{name}.md").write_text("---\n" + json.dumps(value) + "\n---\n# Document\n")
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
    print(result.stderr)
    assert not result.timed_out, result.stderr
    assert result.returncode == 0, result.stderr or result.stdout
    assert result.stdout == "frontmatter Tree layout in Chrome: passed\n"
