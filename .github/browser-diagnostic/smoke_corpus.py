"""Prove marker semantics on a tiny synthetic tree using the pinned functions."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def capture(script: str, root: Path) -> dict[str, str]:
    result = subprocess.run([sys.executable, str(HERE / script), str(root)], check=True, capture_output=True, text=True)
    return json.loads(result.stdout)


with tempfile.TemporaryDirectory(prefix="mb-corpus-marker-") as directory:
    root = Path(directory)
    nested = root / "nested"
    nested.mkdir()
    payload = nested / "public-fixture.txt"
    payload.write_text("synthetic\n")
    before = capture("fingerprint.py", root)
    assert capture("corpus-marker.py", root)["launch_marker"] == before["launch_marker"]
    facts = payload.stat()
    os.utime(payload, ns=(facts.st_atime_ns, facts.st_mtime_ns + 1_000_000))
    deep_changed = capture("fingerprint.py", root)
    assert deep_changed["fingerprint"] != before["fingerprint"]
    assert deep_changed["launch_marker"] == before["launch_marker"]
    (root / "added-at-root.txt").write_text("synthetic\n")
    assert capture("corpus-marker.py", root)["launch_marker"] != before["launch_marker"]

(HERE / "smoke-corpus-filesystem.json").write_text(json.dumps({"status": "passed", "checks": [
    "cheap marker matches the same pinned full-fingerprint output",
    "deep entry mtime mutation changes full hash while cheap root marker remains unchanged",
    "root entry mutation changes cheap marker",
], "synthetic_only": True}, indent=2) + "\n")
print("Pinned corpus-marker filesystem smoke passed on a tiny synthetic tree.")
