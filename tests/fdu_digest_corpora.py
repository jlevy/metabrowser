"""The corpora the digest differential compares providers on (``tests/test_fdu_digest.py``).

Each builder writes one tree under a directory it is given and returns the root to
serve. Together they hold the shapes two providers have answered differently: ignore
rules outside a repository and above a served subdirectory (D2), a rule that matches
what is inside a directory, a POSIX backslash in a name (D10), symlinks, empty folders,
a hidden folder, compound extensions, and a percent sign; a synthetic corpus of the
benchmark's shape; and a copy of this repository.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Final

from devtools.bench_serving import build_corpus

ROOT: Final = Path(__file__).resolve().parents[1]
# Files in the synthetic corpus: enough for every level of its shape, few enough that
# both providers digest it in seconds.
SYNTHETIC_FILES: Final = 2_000
# Every file written below carries this mtime, so a digest does not depend on the clock.
_MTIME_NS: Final = 1_700_000_000_000_000_000


def _write(root: Path, *relative: str) -> None:
    for rel in relative:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(rel, encoding="utf-8")


def _repository(root: Path) -> None:
    (root / ".git").mkdir(parents=True)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")


def _pinned(root: Path) -> Path:
    for path in (*root.rglob("*"), root):
        if not path.is_symlink():
            os.utime(path, ns=(_MTIME_NS, _MTIME_NS))
    return root


def no_repo(base: Path) -> Path:
    """A folder in no repository, holding .gitignore files (D2)."""

    root = base / "no-repo"
    (root / ".gitignore").parent.mkdir(parents=True)
    (root / ".gitignore").write_text("*.log\n", encoding="utf-8")
    (root / "proj").mkdir()
    (root / "proj" / ".gitignore").write_text("build/\n", encoding="utf-8")
    _write(root, "a.txt", "x.log", "proj/src/main.py", "proj/build/out.bin", "proj/trace.log")
    return _pinned(root)


def repo_subdirectory(base: Path) -> Path:
    """A repository whose root ignores what lies in `sub`, served at `sub` (D2, F21)."""

    repository = base / "repo-subdirectory"
    _repository(repository)
    (repository / ".gitignore").write_text("*.log\nsub/generated/\n", encoding="utf-8")
    _write(
        repository,
        "sub/keep.txt",
        "sub/y.log",
        "sub/deep/z.log",
        "sub/deep/k.py",
        "sub/generated/g.txt",
    )
    _pinned(repository)
    return repository / "sub"


def backslash(base: Path) -> Path:
    """Names with a POSIX backslash beside names that sort around it (D10, F2)."""

    root = base / "backslash"
    _repository(root)
    names = ("a\\b.txt", "a%b.txt", "a.txt", "aZb.txt", "a_b.txt", "a]b.txt", "a$b.txt", "a&b.txt")
    _write(root, *names)
    return _pinned(root)


def directory_glob(base: Path) -> Path:
    """A rule that matches what is inside a directory, `**/gen/**`, which git applies to
    the directory itself too (`git check-ignore` names `x/gen/`)."""

    root = base / "directory-glob"
    _repository(root)
    (root / "other").mkdir()
    (root / "other" / ".gitignore").write_text("**/gen/**\n", encoding="utf-8")
    _write(root, "other/x/gen/y/z.c", "other/x/keep.c", "top.c")
    return _pinned(root)


def mixed(base: Path) -> Path:
    """Symlinks, empty folders, a hidden folder, compound extensions, and odd names."""

    root = base / "mixed"
    _repository(root)
    (root / "only-links").mkdir()
    (root / "empty" / "nested-empty").mkdir(parents=True)
    _write(
        root,
        ".hidden/h.txt",
        "docs/README.md",
        "archive.tar.gz",
        "Makefile",
        "100%.txt",
        "UPPER.JPG",
    )
    (root / "only-links" / "link").symlink_to("../docs/README.md")
    (root / "dirlink").symlink_to("docs")
    return _pinned(root)


def synthetic(base: Path) -> Path:
    """The benchmark's synthetic shape (`devtools/bench_serving.build_corpus`)."""

    root = base / "synthetic"
    build_corpus(root, SYNTHETIC_FILES)
    return _pinned(root)


def repository_copy(base: Path) -> Path:
    """This repository's tracked files, as `git archive` writes them."""

    root = base / "repository"
    root.mkdir(parents=True)
    archive = subprocess.run(
        ["git", "-C", str(ROOT), "archive", "HEAD"], capture_output=True, check=True
    ).stdout
    subprocess.run(["tar", "-x", "-C", str(root)], input=archive, check=True)
    _repository(root)
    return _pinned(root)


CORPORA: Final[Mapping[str, Callable[[Path], Path]]] = {
    "no-repo": no_repo,
    "repo-subdirectory": repo_subdirectory,
    "backslash": backslash,
    "directory-glob": directory_glob,
    "mixed": mixed,
    "synthetic": synthetic,
    "repository": repository_copy,
}
"""Each corpus's builder, by the name ``tests/provider_differences.py`` gives it."""

__all__ = ["CORPORA", "SYNTHETIC_FILES"]
