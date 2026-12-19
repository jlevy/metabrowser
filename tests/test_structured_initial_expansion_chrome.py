"""Exercise stamped plugin URLs, exact-fit excerpts and keyboard-opened large Trees."""

from __future__ import annotations

import json
import os
import socket
import sys
from pathlib import Path

import pytest

from tests.process_group import GROUP_STOP_S, PROFILE_TEARDOWN_S, run_in_own_group
from tests.required_tools import require_chrome, require_node

SESSION = Path(__file__).parent / "dom" / "structured-initial-expansion-chrome.mjs"
# One server and Chrome start, followed by file and Markdown navigation. Match the
# existing served Overview session's cold-start allowance (test_overview_readme_toc_chrome.py).
SESSION_TIMEOUT_S = 100
LIFECYCLE_S = SESSION_TIMEOUT_S + GROUP_STOP_S + PROFILE_TEARDOWN_S
pytestmark = pytest.mark.timeout(LIFECYCLE_S + 10)


def test_structured_initial_expansion_in_served_chrome(
    tmp_path: Path, chrome_profile: Path
) -> None:
    root = tmp_path / "served"
    root.mkdir()
    (root / "wide.json").write_text(json.dumps(list(range(2000))))
    fields = {f"field-{index}": index for index in range(16)}
    mixed = {"wide": list(range(20)), "small": {"a": True}, "deep": {"a": {"b": {"c": 1}}}}
    (root / "doc.md").write_text(
        "---\n"
        + json.dumps(fields)
        + "\n---\n# Document\n\n```json\n"
        + json.dumps(mixed)
        + "\n```\n"
    )
    overflow = {f"entry-{index:02}": index for index in range(42)}
    (root / "overflow.md").write_text(
        "---\n"
        + json.dumps(overflow)
        + "\n---\n# Overflow\n\nSee [the missing section](#nowhere).\n"
    )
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
    assert result.stdout == "structured expansion in served Chrome: passed\n"
