"""fdu's source at ``vendor/fdu``: pinned to a release, and out of every check.

The Git submodule at ``vendor/fdu`` is a reference that nothing builds, imports, or
ships (docs/development.md, "Vendored Source"). Two properties make it safe to
initialize.

**Its pin is a release.** The commit it records is :data:`FDU_SOURCE_COMMIT`, the commit
of fdu's tag :data:`FDU_SOURCE_TAG`, and where the submodule's objects are here, that
commit's own manifest says it is that release. These two constants are the pin's one
record; a change that makes fdu a dependency holds :data:`FDU_SOURCE_TAG` to the release
it installs, so the pin and the release move together.

**No tool that walks this tree reaches it**, so initializing it changes no verdict. Each
tool is held out by one of three means, checked here for every path ``.gitmodules``
declares, so a submodule added anywhere else fails until each tool leaves it out too:

- *It names what it reads*, and nothing it names reaches a submodule: BasedPyright's
  ``include``, pytest's ``testpaths``, each TypeScript project ``devtools/lint.py`` checks,
  Biome's ``includes``, and the trees ``devtools/lint.py`` hands Ruff, BasedPyright,
  codespell, and Biome, which the Makefile's ``format`` target names too.
- *It lists files through git*, which lists none inside a submodule: the Markdown set
  ``devtools/lint.py`` spell-checks, the filename check in ``devtools/source_naming.py``,
  and ``tests/test_docs_discipline.py``. Where git cannot list the tree, the first two
  skip ``vendor`` by name.
- *It walks the directory and excludes it*: Flowmark (``.flowmarkignore``), Hatch's sdist
  (``[tool.hatch.build] exclude``, which ``devtools/check_distribution.py`` backs by
  refusing a top-level ``vendor/``), a bare Ruff or codespell run (``pyproject.toml``),
  and the public-hygiene scan, which prunes another repository's work tree.

The changelog, parity, and golden checks read only their own directories.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any, Final

import pytest
from pathspec import GitIgnoreSpec

from devtools import public_hygiene
from tests.required_tools import require_git

# The fdu release whose source vendor/fdu holds, and the commit its tag names there.
FDU_SOURCE_TAG: Final = "v0.6.0"
FDU_SOURCE_COMMIT: Final = "4450be7e58b1e87a3d2b0fc8ffc0e8646e5b7a09"

REPO_ROOT: Final = Path(__file__).resolve().parent.parent
FDU_SOURCE: Final = "vendor/fdu"
# The commit's own record of its release: maturin takes the wheel's version from it.
FDU_RELEASE_MANIFEST: Final = "crates/fdu-py/Cargo.toml"
LINT: Final = REPO_ROOT / "devtools" / "lint.py"


def _git(*args: str, cwd: Path = REPO_ROOT) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True, timeout=30
    ).stdout


def _toml(name: str) -> dict[str, Any]:
    return tomllib.loads((REPO_ROOT / name).read_text(encoding="utf-8"))


def _submodules() -> list[str]:
    """Every submodule path ``.gitmodules`` declares."""

    require_git()
    listed = _git("config", "--file", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$")
    paths = [line.split(" ", 1)[1] for line in listed.splitlines()]
    assert FDU_SOURCE in paths, f".gitmodules declares {paths}, without {FDU_SOURCE}"
    return paths


def _module_constant(path: Path, name: str) -> list[str]:
    """A module-level list of strings, read from source rather than by importing it.

    Importing ``devtools/lint.py`` would run its git listing and reconfigure Rich's
    console for the whole test process.
    """

    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in node.targets
        ):
            value = ast.literal_eval(node.value)
            assert isinstance(value, list), f"{path.name}'s {name} is not a list"
            return [str(item) for item in value]
    raise AssertionError(f"{path.name} assigns no {name}")


# ---- The pin ----


def test_the_vendored_fdu_is_the_source_of_its_pinned_release() -> None:
    require_git()
    recorded = _git("ls-tree", "HEAD", "--", FDU_SOURCE).split()
    assert recorded, f"HEAD records nothing at {FDU_SOURCE}"
    mode, kind, commit, _path = recorded
    assert (mode, kind) == ("160000", "commit"), f"{FDU_SOURCE} is not a submodule at HEAD"
    assert commit == FDU_SOURCE_COMMIT, (
        f"HEAD records fdu at {commit}, and FDU_SOURCE_COMMIT is {FDU_SOURCE_COMMIT}; "
        "moving the pin moves both, with FDU_SOURCE_TAG"
    )

    # A clone that never initialized the submodule, as CI's checkout is, holds only the
    # recorded commit. Where its objects are here, the commit names its own release, and
    # the tag, where it was fetched, names the commit.
    checkout = REPO_ROOT / FDU_SOURCE
    if not (checkout / ".git").exists():
        return
    if _present(checkout, f"{FDU_SOURCE_COMMIT}^{{commit}}"):
        manifest = tomllib.loads(
            _git("show", f"{FDU_SOURCE_COMMIT}:{FDU_RELEASE_MANIFEST}", cwd=checkout)
        )
        release = manifest["package"]["version"]
        assert f"v{release}" == FDU_SOURCE_TAG, (
            f"{FDU_SOURCE_COMMIT} is fdu {release}, not the release FDU_SOURCE_TAG names, "
            f"{FDU_SOURCE_TAG}"
        )
    tag = f"refs/tags/{FDU_SOURCE_TAG}^{{commit}}"
    if _present(checkout, tag):
        tagged = _git("rev-parse", "--verify", tag, cwd=checkout).strip()
        assert tagged == FDU_SOURCE_COMMIT, f"{FDU_SOURCE_TAG} is {tagged} in {FDU_SOURCE}"


def _present(checkout: Path, revision: str) -> bool:
    """Whether *revision* resolves in the submodule's own repository."""

    return (
        subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", revision],
            cwd=checkout,
            capture_output=True,
            timeout=30,
            check=False,
        ).returncode
        == 0
    )


# ---- Kept out of every check ----


def _reaches(pattern: str, path: str) -> bool:
    """Whether an include pattern can name a file under *path*: its literal prefix, up to
    the first glob, is the repository, *path*, or a directory on either side of it."""

    fixed = pattern.split("*", 1)[0].removeprefix("./").rstrip("/")
    return (
        fixed in ("", ".")
        or path == fixed
        or f"{path}/".startswith(f"{fixed}/")
        or (fixed.startswith(f"{path}/"))
    )


def _named_scopes() -> dict[str, list[str]]:
    """What each tool that names its inputs reads, as repository-relative patterns."""

    pyproject = _toml("pyproject.toml")
    scopes = {
        "BasedPyright's include": pyproject["tool"]["basedpyright"]["include"],
        "pytest's testpaths": pyproject["tool"]["pytest"]["ini_options"]["testpaths"],
        "devtools/lint.py's SRC_PATHS": _module_constant(LINT, "SRC_PATHS"),
        "devtools/lint.py's BIOME_PATHS": _module_constant(LINT, "BIOME_PATHS"),
        "biome.json's includes": [
            pattern
            for pattern in json.loads((REPO_ROOT / "biome.json").read_text(encoding="utf-8"))[
                "files"
            ]["includes"]
            if not pattern.startswith("!")
        ],
    }
    for name in _module_constant(LINT, "TSC_CONFIGS"):
        config = json.loads((REPO_ROOT / name).read_text(encoding="utf-8"))
        base = Path(name).parent.as_posix()
        prefix = "" if base == "." else f"{base}/"
        named = [*config.get("include", []), *config.get("files", [])]
        scopes[f"{name}'s include and files"] = [f"{prefix}{pattern}" for pattern in named]
    return scopes


def test_no_tool_that_names_its_inputs_names_a_submodule() -> None:
    reaching = [
        f"{tool} reaches {path} through {pattern!r}"
        for path in _submodules()
        for tool, patterns in _named_scopes().items()
        for pattern in patterns
        if _reaches(pattern, path)
    ]
    assert not reaching, "\n".join(reaching)


def test_the_reach_rule_sees_what_it_must() -> None:
    assert _reaches(".", "vendor/fdu")
    assert _reaches("**/*.js", "vendor/fdu")
    assert _reaches("vendor", "vendor/fdu")
    assert _reaches("vendor/fdu/crates/**/*.py", "vendor/fdu")
    assert not _reaches("src", "vendor/fdu")
    assert not _reaches("src/metabrowser/static/**/*.js", "vendor/fdu")
    assert not _reaches("vendor-notes", "vendor/fdu")


def test_flowmark_and_the_sdist_exclude_every_submodule() -> None:
    flowmark = GitIgnoreSpec.from_lines(
        (REPO_ROOT / ".flowmarkignore").read_text(encoding="utf-8").splitlines()
    )
    sdist = GitIgnoreSpec.from_lines(_toml("pyproject.toml")["tool"]["hatch"]["build"]["exclude"])
    for path in _submodules():
        assert flowmark.match_file(f"{path}/README.md"), f".flowmarkignore leaves {path} in"
        assert sdist.match_file(f"{path}/README.md"), f"the sdist's exclude leaves {path} in"
    assert sdist.match_file(".gitmodules"), "the sdist's exclude leaves .gitmodules in"


def test_a_bare_ruff_or_codespell_run_leaves_every_submodule_out(tmp_path: Path) -> None:
    """Both read this repository's ``pyproject.toml``; run each over a tree laid out like
    it, with a file each tool must report outside the submodules and inside each one."""

    tool = _toml("pyproject.toml")["tool"]
    (tmp_path / "pyproject.toml").write_text(
        f"[tool.ruff]\nextend-exclude = {json.dumps(tool['ruff']['extend-exclude'])}\n"
        f"[tool.codespell]\nskip = {json.dumps(tool['codespell']['skip'])}\n",
        encoding="utf-8",
    )
    # A misspelling codespell knows, escaped so that this file does not carry it.
    misspelled = "T\x65h"
    submodules = _submodules()
    for directory in ("src", *submodules):
        (tmp_path / directory).mkdir(parents=True, exist_ok=True)
        (tmp_path / directory / "probe.py").write_text("import os\n", encoding="utf-8")
        (tmp_path / directory / "probe.md").write_text(f"{misspelled} probe.\n", encoding="utf-8")

    def reported(*command: str) -> set[str]:
        output = subprocess.run(
            [sys.executable, "-m", *command],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        ).stdout
        return {
            directory
            for directory in ("src", *submodules)
            if f"{directory}/probe." in output.replace("\\", "/")
        }

    assert reported("ruff", "check", "--no-cache", "--show-files", ".") == {"src"}
    assert reported("codespell_lib") == {"src"}


def test_the_hygiene_scan_prunes_another_repositorys_work_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "page.md").write_text("A page.\n", encoding="utf-8")
    for path in _submodules():
        (tmp_path / path).mkdir(parents=True)
        (tmp_path / path / ".git").write_text("gitdir: ../.git/modules/fdu\n", encoding="utf-8")
        (tmp_path / path / "README.md").write_text("Another project's page.\n", encoding="utf-8")
    monkeypatch.setattr(public_hygiene, "ROOT", tmp_path)

    assert public_hygiene._text_files() == [tmp_path / "docs" / "page.md"]
