"""Folder offer predicate for the Code Analysis tab.

Runs off the event loop for filesystem folders only (non-filesystem Git pins and bare
mirrors never invoke ``[[view]] offer``).
"""

from __future__ import annotations

from pathlib import Path


def offers_code_analysis(path: Path) -> bool:
    """Offer the Code tab for any existing local directory."""
    return path.is_dir()


__all__ = ["offers_code_analysis"]
