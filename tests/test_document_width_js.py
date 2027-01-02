"""Browserless coverage for the persisted document reading-width setting."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from metabrowser.settings import DOC_MAX_CHARS_DEFAULT
from tests.required_tools import require_node

SESSION_JS = Path(__file__).resolve().parent / "dom" / "document-width-session.js"


def test_document_width_session() -> None:
    require_node()
    result = subprocess.run(
        ["node", str(SESSION_JS)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, (
        f"Document-width session failed:\nstdout: {result.stdout!r}\nstderr: {result.stderr!r}"
    )
    payload = json.loads(result.stdout)
    assert payload["authority"]["default"] == DOC_MAX_CHARS_DEFAULT
    assert payload["storedProfiles"] == {
        "existing": 118,
        "fresh": DOC_MAX_CHARS_DEFAULT,
        "malformed": DOC_MAX_CHARS_DEFAULT,
    }
    assert payload["committedApply"]["persisted"] == str(DOC_MAX_CHARS_DEFAULT)
