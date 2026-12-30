"""Reject private workspace residue before Metabrowser is published."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from devtools.changelog import FRAGMENT_QUEUES, is_fragment

ROOT = Path(__file__).resolve().parents[1]
GIT_CHECK_IGNORE_TIMEOUT_SECONDS = 30
SKIP_PARTS = {".git", ".venv", "dist", "node_modules", "__pycache__"}
SKIP_ROOTS = (
    ROOT / ".tbd" / "docs",
    # Machine-generated issue exports used by tbd sync-failure recovery.
    ROOT / ".tbd" / "workspaces",
    # Vendored first-party Git submodules under vendor/ (vendor/vidtk, vendor/kpress):
    # independent repositories with their own checks that neither distribution includes.
    # Git also refuses `check-ignore` on a path inside a submodule, which would end the
    # scan's ignore filtering for every path in the same batch.
    ROOT / "vendor",
)
COMMON_DOC_FOOTER = "This document follows common-doc-guidelines.md."
COMMON_DOC_EXEMPT_ROOTS = (
    ROOT / ".agents" / "skills",
    ROOT / ".claude" / "skills",
    # Tier agent definitions that `tbd setup` writes and rewrites.
    ROOT / ".claude" / "agents",
    # Golden CLI captures; `make golden-update` rewrites their content.
    ROOT / "tests" / "golden",
)
COMMON_DOC_EXEMPT_FILES = {
    ROOT / "tests" / "manual-fixtures" / "overview.md",
    # Generated index for forked tbd docs; `tbd docs` commands rewrite it.
    ROOT / "docs" / "tbd" / "README.md",
}
BANNED_TOKEN_HASHES: dict[str, str] = {
    "31523fdddcd5294e2bc6cc775fba79e2597e6d45bc0a995c548493038ebea33f": "private name",
    "431c8f4eb977db1139192b703a0dbb36e9e3d89352c6983851ead2faf62a40a8": "private name",
    "2d53000528ed0be7f64e8498c577123bb9bbbb560223db2e0f70dd690e2b1aa1": "private name",
    "b526066864bb66f02f74b77aca24fa328c325c6f6d71f6efbf9957b874490b55": "private name",
    "e498282813b5fd5e888a0b7ea0a2da392447b2f9bb3a3f8cecbec00c27a0f1b9": "private name",
    "5b07a3b9cb35d98a05f18953b21f9768408adfd1816adc85ed70105fc826bb22": "private name",
    "a833bf726937b154114a299f100ee4eaa7f12ade82b1901f9d98c721df8bf5e4": "private name",
    "7db84657b37ddf61debdabcc7a71405574ff0daf5aa2e1775241c5bb07d407d3": "private name",
    "772f69d755ecccbba56351e6c3b53ef408e75ccdcac2dbf6adc5f5a291e7b498": "private name",
    "31aafbde8c01354c3f87bfe48a275df10d4007749369b35b139ac9da01e4f80f": "private name",
    "40fc2a07d586bb898773ec9ed4c696889e5530d33aa1109db97f4af07f7f3d2d": "private name",
    "6ec084924a26e0b8d74aed80306fd4212cd96dbe1be6371ad8d48652c27b732a": "private name",
}
TOKEN_PATTERN = re.compile(r"[a-z][a-z0-9_-]*", re.IGNORECASE)
_LOWER_TOKEN_PATTERN = re.compile(r"[a-z][a-z0-9_-]*")
ISSUE_ID_PATTERN = re.compile(r"\b([a-z][a-z0-9]{1,15})-[a-z0-9]{4,}\b", re.IGNORECASE)
_LOWER_ISSUE_ID_PATTERN = re.compile(r"\b([a-z][a-z0-9]{1,15})-[a-z0-9]{4,}\b")
_LOWER_PR_PATTERN = re.compile(r"\bpr[- ]?#?\d+\b")
_DANGLING_DOC_SUBSTRINGS = (
    "browser-smoke.playbook.md",
    "realtime-debugging.runbook.md",
    "metabrowser-plugins.md",
    "kpress-design.md",
)
PRIVATE_ISSUE_PREFIX_HASHES = frozenset(
    {"0035e3bed3a10ebe81bc85bbf80cc092871ba344926efa491f195e36cc7e003b"}
)
GIT_LOCAL_ENV_FALLBACK = frozenset(
    {
        "GIT_COMMON_DIR",
        "GIT_DIR",
        "GIT_INDEX_FILE",
        "GIT_PREFIX",
        "GIT_WORK_TREE",
    }
)
# The 27 characters Windows-1252 puts at bytes 0x80-0x9F, which leaves five undefined.
_CP1252_HIGH = bytes(range(0x80, 0xA0)).decode("cp1252", errors="ignore")
BANNED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "private guidance path",
        re.compile(r"\bdocs/general/", re.IGNORECASE),
    ),
    ("private pull-request reference", re.compile(r"\bPR[- ]?#?\d+\b", re.IGNORECASE)),
    ("private home path", re.compile(r"/(?:Users|home)/[^/\s]+(?=/|\s|$)")),
    (
        "dangling legacy documentation name",
        re.compile(
            r"browser-smoke\.playbook\.md|"
            r"realtime-debugging\.runbook\.md|"
            r"metabrowser-plugins\.md|"
            r"(?<!/)kpress-design\.md"
        ),
    ),
    # UTF-8 read as Latin-1 and written back as UTF-8, which a merge once did to
    # six stylesheet comment lines: a U+2000-U+27FF character such as a box rule
    # or an ellipsis becomes U+00E2 and a C1 control, a Latin-1 symbol such as
    # the middle dot gains a U+00C2, and an accented letter becomes U+00C3 and
    # one more. Read as Windows-1252 instead, the commoner accident, the same
    # U+2000-U+27FF character becomes U+00E2 and one of the 27 characters that
    # code page puts at bytes 0x80-0x9F, as a curly apostrophe becomes U+00E2,
    # the euro sign, and the trade mark sign. The `.*` takes the rest of the
    # line, so a line is named once.
    (
        "double-encoded UTF-8",
        re.compile(
            r"(?:\xe2[\x80-\x9f]|\xc2[\xa0-\xbf]|\xc3[\x80-\xbf]"
            rf"|\xe2[{re.escape(_CP1252_HIGH)}]).*"
        ),
    ),
)
STALE_IMPLEMENTATION_MARKER_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_.])P\d+(?:\.\d+)*\b|"
    r"(?i:\b(?:pre-)?phase\s+\d+(?:[A-Za-z]|\.\d+|/\d+)*\b)|"
    r"(?i:\borigin/main\b)|"
    r"(?i:\bdesign-system consolidation plan\b)|"
    r"(?i:\bfollow-up spec\b)"
)


def _is_implementation_source(source: str) -> bool:
    normalized = source.replace("\\", "/").lstrip("./")
    if normalized.startswith("metabrowser/docs/"):
        # The wheel installs these manuals from the repository's docs directory.
        return False
    if normalized.endswith("tests/test_public_hygiene.py"):
        # This test module contains the marker strings as deliberate fixtures.
        return False
    return (
        normalized.startswith("metabrowser/")
        or "/src/metabrowser/" in f"/{normalized}"
        or normalized.startswith("tests/")
        or "/tests/" in f"/{normalized}"
    )


@lru_cache(maxsize=1)
def _git_local_env_names() -> frozenset[str]:
    """Environment variables git considers repository-local.

    Invariant for the life of the process, and this is now asked once per
    walked directory rather than once per run, so it is answered from a cache:
    the walk below prunes to the tracked tree, which is hundreds of directories
    on a real checkout and was hundreds of redundant `git` spawns.
    """
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--local-env-vars"],
            capture_output=True,
            text=True,
            timeout=GIT_CHECK_IGNORE_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return GIT_LOCAL_ENV_FALLBACK
    if result.returncode != 0:
        return GIT_LOCAL_ENV_FALLBACK
    return frozenset(result.stdout.splitlines())


def _git_env() -> dict[str, str]:
    env = os.environ.copy()
    for name in _git_local_env_names():
        env.pop(name, None)
    return env


def _git_ignored(paths: list[Path]) -> set[Path]:
    """Return the subset of ``paths`` that git ignores.

    Only published content is in scope: tracked files plus what the build packs
    into the sdist/wheel (that artifact is scanned separately in
    ``check_distribution``). ``git check-ignore`` consults the index, so tracked
    files are never reported even when they match a pattern; it flags only
    untracked, ignored residue such as a contributor's ``.claude/
    settings.local.json`` (which Claude Code writes with absolute home paths).
    Falls back to an empty set when git is unavailable or ``ROOT`` is not a work
    tree, preserving the original full scan.
    """
    if not paths:
        return set()
    stdin = "".join(f"{path.relative_to(ROOT)}\0" for path in paths)
    try:
        result = subprocess.run(
            ["git", "-C", str(ROOT), "check-ignore", "--stdin", "-z"],
            input=stdin,
            capture_output=True,
            text=True,
            timeout=GIT_CHECK_IGNORE_TIMEOUT_SECONDS,
            check=False,
            env=_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    # 0 = at least one path ignored, 1 = none ignored; anything else (e.g. 128
    # outside a work tree) means we could not classify, so scan everything.
    if result.returncode not in (0, 1):
        return set()
    return {ROOT / path for path in result.stdout.split("\0") if path}


def _git_candidate_files() -> list[Path] | None:
    """Enumerate tracked and untracked non-ignored files in a single git call.

    Returns ``None`` when git is unavailable or ``ROOT`` is not a git work tree,
    allowing callers to fall back to walking the filesystem.
    """
    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(ROOT),
                "ls-files",
                "--cached",
                "--others",
                "--exclude-standard",
                "-z",
            ],
            capture_output=True,
            text=True,
            timeout=GIT_CHECK_IGNORE_TIMEOUT_SECONDS,
            check=False,
            env=_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    self_path = Path(__file__).resolve()
    seen: set[Path] = set()
    candidates: list[Path] = []
    for relative in sorted(name for name in result.stdout.split("\0") if name):
        rel_path = Path(relative)
        if SKIP_PARTS.intersection(rel_path.parts):
            continue
        path = ROOT / rel_path
        if path in seen or path == self_path:
            continue
        if any(path.is_relative_to(skip_root) for skip_root in SKIP_ROOTS):
            continue
        if not path.is_file():
            continue
        seen.add(path)
        candidates.append(path)
    return candidates


def _walk_candidate_files() -> list[Path]:
    """Fallback filesystem walk when ``ROOT`` is outside a git work tree."""
    self_path = Path(__file__).resolve()
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        here = Path(dirpath)
        # A skip root's own ancestors stay walkable: only the root itself and
        # what is under it drop out, which is how `.tbd/docs` is skipped
        # without skipping `.tbd`.
        candidates = [
            here / name
            for name in dirnames
            if name not in SKIP_PARTS
            and not any((here / name).is_relative_to(skip_root) for skip_root in SKIP_ROOTS)
        ]
        ignored_dirs = _git_ignored(candidates)
        dirnames[:] = sorted(
            directory.name for directory in candidates if directory not in ignored_dirs
        )
        for name in sorted(filenames):
            path = here / name
            if path == self_path or name in SKIP_PARTS:
                continue
            if any(path.is_relative_to(skip_root) for skip_root in SKIP_ROOTS):
                continue
            files.append(path)
    ignored = _git_ignored(files)
    return [path for path in files if path not in ignored]


def _iter_text_files() -> Iterator[tuple[Path, str]]:
    """Yield ``(path, text)`` once for each UTF-8 candidate file in scope."""
    candidates = _git_candidate_files()
    if candidates is None:
        candidates = _walk_candidate_files()
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        yield path, text


def _text_files() -> list[Path]:  # pyright: ignore[reportUnusedFunction]
    """Every candidate UTF-8 text file in the work tree, ignored trees excluded."""
    return [path for path, _text in _iter_text_files()]


@lru_cache(maxsize=262144)
def _sha256_hex(lower_token: str) -> str:
    return hashlib.sha256(lower_token.encode()).hexdigest()


def _banned_pattern_may_match(label: str, text: str, lowered_text: str) -> bool:
    """Cheap necessary pre-filter before running regex ``finditer`` on *text*."""
    if label == "private guidance path":
        return "docs/general/" in lowered_text
    if label == "private pull-request reference":
        return "pr" in lowered_text and _LOWER_PR_PATTERN.search(lowered_text) is not None
    if label == "private home path":
        return "/Users/" in text or "/home/" in text
    if label == "dangling legacy documentation name":
        return any(name in text for name in _DANGLING_DOC_SUBSTRINGS)
    if label == "double-encoded UTF-8":
        return not text.isascii() and ("\xe2" in text or "\xc2" in text or "\xc3" in text)
    return True


def find_hygiene_findings(source: str, text: str) -> list[str]:
    """Return public-hygiene findings for a path or archive member."""
    # Vendored third-party browser bundles are upstream artifacts verified
    # byte-for-byte against static/vendor/manifest.json; their minified
    # identifiers are not repository prose. One rule here covers both the
    # working-tree scan and the built-archive scan.
    if "static/vendor/" in source.replace("\\", "/"):
        return []
    findings: list[str] = []
    combined = f"{source}\n{text}"
    lowered_source = source.lower()
    lowered_text = text.lower()
    unique_tokens = set(_LOWER_TOKEN_PATTERN.findall(lowered_source))
    unique_tokens.update(_LOWER_TOKEN_PATTERN.findall(lowered_text))

    has_banned_token = False
    has_private_issue = False
    for token in unique_tokens:
        if not has_banned_token and _sha256_hex(token) in BANNED_TOKEN_HASHES:
            has_banned_token = True
        if not has_private_issue and "-" in token:
            for prefix in _LOWER_ISSUE_ID_PATTERN.findall(token):
                if _sha256_hex(prefix) in PRIVATE_ISSUE_PREFIX_HASHES:
                    has_private_issue = True
                    break

    if has_banned_token:
        for match in TOKEN_PATTERN.finditer(combined):
            digest = _sha256_hex(match.group(0).lower())
            label = BANNED_TOKEN_HASHES.get(digest)
            if label is not None:
                line = text.count("\n", 0, max(0, match.start() - len(source) - 1)) + 1
                findings.append(f"{source}:{line}: {label}")
    if has_private_issue:
        for match in ISSUE_ID_PATTERN.finditer(combined):
            prefix_digest = _sha256_hex(match.group(1).lower())
            if prefix_digest in PRIVATE_ISSUE_PREFIX_HASHES:
                line = text.count("\n", 0, max(0, match.start() - len(source) - 1)) + 1
                findings.append(f"{source}:{line}: copied issue identifier")
    for label, pattern in BANNED_PATTERNS:
        if not _banned_pattern_may_match(label, text, lowered_text):
            continue
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            findings.append(f"{source}:{line}: {label}")
    if _is_implementation_source(source):
        for match in STALE_IMPLEMENTATION_MARKER_PATTERN.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            findings.append(f"{source}:{line}: stale implementation-plan marker")
    return findings


def find_documentation_findings(path: Path, text: str) -> list[str]:
    """Return common-document-policy findings for a repository file."""
    if path.suffix.lower() != ".md":
        return []
    if path in COMMON_DOC_EXEMPT_FILES:
        return []
    if any(path.is_relative_to(root) for root in COMMON_DOC_EXEMPT_ROOTS):
        return []
    relative = path.relative_to(ROOT).as_posix()
    # Fragments supply bullets for the release document, which carries the footer.
    if any(is_fragment(relative, queue) for queue in FRAGMENT_QUEUES):
        return []
    if COMMON_DOC_FOOTER not in text:
        return [f"{relative}: missing common-doc-guidelines footer"]
    return []


def main() -> int:
    findings: list[str] = []
    for path, text in _iter_text_files():
        relative = path.relative_to(ROOT)
        findings.extend(find_hygiene_findings(str(relative), text))
        findings.extend(find_documentation_findings(path, text))
    if findings:
        print("Public hygiene check failed:")
        print("\n".join(f"- {finding}" for finding in findings))
        return 1
    print("Public hygiene checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
