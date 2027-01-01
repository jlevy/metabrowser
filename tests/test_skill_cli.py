"""Unit, failure-injection, drift, and doctor tests for `metab skill`."""

from __future__ import annotations

import io
import json
import os
import tomllib
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path

import pytest

from metabrowser.cli.app import run_cli
from metabrowser.cli.doctor import doctor_checks, skill_check
from metabrowser.cli.present import DoctorOpenIn
from metabrowser.cli.skill import (
    CLAUDE_RELATIVE_LINK_TARGET,
    OPENAI_AGENT_FILE,
    SKILL_ENTRY_FILE,
    SkillBundle,
    bundled_skill_root,
    compute_bundle_digest,
    install_skill,
    read_skill_bundle,
    show_skill_markdown,
    skill_status,
    uninstall_skill,
    validate_skill_tree,
)
from metabrowser.errors import CLIError

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO_SKILL_DIR = REPO_ROOT / "skills" / "metabrowser"


@dataclass(frozen=True)
class _CLIResult:
    exit_code: int
    stdout: str
    stderr: str

    @property
    def output(self) -> str:
        return self.stdout + self.stderr


def _invoke(
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> _CLIResult:
    saved_env: dict[str, str | None] = {}
    if env:
        for key, value in env.items():
            saved_env[key] = os.environ.get(key)
            os.environ[key] = value
    previous_cwd = Path.cwd()
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    exit_code = 0
    try:
        if cwd is not None:
            os.chdir(cwd)
        with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
            try:
                run_cli(args, prog_name="metab")
            except SystemExit as exc:
                exit_code = exc.code if isinstance(exc.code, int) else 1
    finally:
        if cwd is not None:
            os.chdir(previous_cwd)
        for key, old in saved_env.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
    return _CLIResult(
        exit_code=exit_code,
        stdout=stdout_buf.getvalue(),
        stderr=stderr_buf.getvalue(),
    )


def _sample_bundle(
    *, body: str = "# Metabrowser\n\nBody.\n", extra: dict[str, bytes] | None = None
) -> SkillBundle:
    files: dict[str, bytes] = {
        SKILL_ENTRY_FILE: (
            "---\n"
            "name: metabrowser\n"
            "description: Browse files and pull requests with Metabrowser.\n"
            "---\n"
            f"{body}"
        ).encode(),
        OPENAI_AGENT_FILE: (
            b"interface:\n"
            b'  display_name: "Metabrowser"\n'
            b'  short_description: "Browse directories and files with Metabrowser"\n'
        ),
    }
    if extra:
        files.update(extra)
    return SkillBundle(
        name="metabrowser",
        version="0.99.0",
        files=files,
        digest=compute_bundle_digest(files),
    )


# ── Packaging & repo drift tests ──────────────────────────────────


def test_bundled_skill_matches_repository_skills_directory_byte_for_byte() -> None:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    force_include = pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
    assert force_include.get("skills/metabrowser") == "metabrowser/skills/metabrowser"

    bundled = read_skill_bundle(bundled_skill_root())
    repo_files = {
        path.relative_to(REPO_SKILL_DIR).as_posix(): path.read_bytes()
        for path in sorted(REPO_SKILL_DIR.rglob("*"))
        if path.is_file() and path.name != ".DS_Store"
    }
    assert set(bundled.files) == set(repo_files)
    for rel, expected_bytes in repo_files.items():
        assert bundled.files[rel] == expected_bytes, f"skill file drifted: {rel}"

    # The checked-in bundle itself must satisfy every bundle invariant.
    validated = validate_skill_tree(REPO_SKILL_DIR)
    assert compute_bundle_digest(validated) == bundled.digest


# ── Atomic install, idempotence, and rollback on failure ──────────


def test_install_is_idempotent_and_updates_atomically_across_upgrades(tmp_path: Path) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "project"
    home.mkdir()
    cwd.mkdir()

    v1 = _sample_bundle(body="# Version 1\n", extra={"references/old.md": b"old ref\n"})
    v2 = _sample_bundle(
        body="# Version 2\n\nSee [guide](references/new.md).\n",
        extra={"references/new.md": b"new ref\n"},
    )

    first = install_skill(is_global=True, home=home, cwd=cwd, bundle=v1)
    assert first.action == "installed"
    assert first.scope == "global"
    assert first.path == home / ".agents" / "skills" / "metabrowser"
    assert (first.path / "references" / "old.md").is_file()

    # Re-running with the same bundle is idempotent and leaves contents byte-identical.
    second = install_skill(is_global=True, home=home, cwd=cwd, bundle=v1)
    assert second.action == "unchanged"
    assert second.digest == v1.digest

    # Upgrading replaces the whole logical bundle atomically, removing stale files.
    upgraded = install_skill(is_global=True, home=home, cwd=cwd, bundle=v2)
    assert upgraded.action == "updated"
    assert upgraded.digest == v2.digest
    assert not (first.path / "references" / "old.md").exists()
    assert (first.path / "references" / "new.md").read_bytes() == b"new ref\n"
    # No stray staging or rollback sibling directories remain.
    siblings = [p.name for p in first.path.parent.iterdir()]
    assert siblings == ["metabrowser"]


def test_install_restores_previous_bundle_on_publish_rename_failure(tmp_path: Path) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "project"
    home.mkdir()
    cwd.mkdir()

    v1 = _sample_bundle(body="# Stable V1\n")
    v2 = _sample_bundle(body="# Failing V2\n")

    installed = install_skill(is_global=True, home=home, cwd=cwd, bundle=v1)
    target = installed.path

    calls: list[tuple[Path, Path]] = []

    def fail_second_rename(src: Path, dst: Path) -> None:
        calls.append((src, dst))
        if len(calls) == 2:
            raise OSError("simulated rename failure during publish")
        os.rename(src, dst)

    with pytest.raises(CLIError, match="simulated rename failure"):
        install_skill(
            is_global=True,
            home=home,
            cwd=cwd,
            bundle=v2,
            rename_fn=fail_second_rename,
        )

    # Prior v1 bundle must be restored intact, and all temporary/rollback dirs cleaned.
    assert target.is_dir()
    assert compute_bundle_digest(validate_skill_tree(target)) == v1.digest
    assert b"# Stable V1\n" in (target / SKILL_ENTRY_FILE).read_bytes()
    assert [p.name for p in target.parent.iterdir()] == ["metabrowser"]


def test_install_validation_rejects_broken_relative_link_and_bad_frontmatter(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "project"
    home.mkdir()
    cwd.mkdir()

    stable = _sample_bundle(body="# Good\n")
    installed = install_skill(is_global=True, home=home, cwd=cwd, bundle=stable)

    missing_link = _sample_bundle(body="# Broken\n\nSee [missing](references/missing.md).\n")
    with pytest.raises(CLIError, match="missing bundled file"):
        install_skill(is_global=True, home=home, cwd=cwd, bundle=missing_link)

    escaping_link = _sample_bundle(body="# Escape\n\nSee [up](../outside.md).\n")
    with pytest.raises(CLIError, match="escaping skill bundle"):
        install_skill(is_global=True, home=home, cwd=cwd, bundle=escaping_link)

    bad_name_files = {
        SKILL_ENTRY_FILE: b"---\nname: other-tool\ndescription: Wrong name\n---\n# Bad\n",
        OPENAI_AGENT_FILE: stable.files[OPENAI_AGENT_FILE],
    }
    bad_name = SkillBundle(
        name="metabrowser",
        version="0.99.0",
        files=bad_name_files,
        digest=compute_bundle_digest(bad_name_files),
    )
    with pytest.raises(CLIError, match="frontmatter name"):
        install_skill(is_global=True, home=home, cwd=cwd, bundle=bad_name)

    missing_openai_files = {SKILL_ENTRY_FILE: stable.files[SKILL_ENTRY_FILE]}
    missing_openai = SkillBundle(
        name="metabrowser",
        version="0.99.0",
        files=missing_openai_files,
        digest=compute_bundle_digest(missing_openai_files),
    )
    with pytest.raises(CLIError, match="agents/openai.yaml"):
        install_skill(is_global=True, home=home, cwd=cwd, bundle=missing_openai)

    # None of the failed installs disturbed the existing skill or left temp dirs behind.
    assert compute_bundle_digest(validate_skill_tree(installed.path)) == stable.digest
    assert [p.name for p in installed.path.parent.iterdir()] == ["metabrowser"]


# ── Scope selection, --dir, and --claude symlink + fallback copy ──


def test_scopes_global_project_dir_and_claude_symlink_and_copy_fallback(tmp_path: Path) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    custom = tmp_path / "custom-root"
    home.mkdir()
    cwd.mkdir()

    # Default scope (no flags) is --global.
    default_res = install_skill(home=home, cwd=cwd)
    assert default_res.scope == "global"
    assert default_res.path == home / ".agents" / "skills" / "metabrowser"

    # --project with --claude creates a relative symlink.
    proj_res = install_skill(is_project=True, claude=True, home=home, cwd=cwd)
    assert proj_res.scope == "project"
    assert proj_res.path == cwd / ".agents" / "skills" / "metabrowser"
    assert proj_res.claude is not None
    assert proj_res.claude.action == "installed"
    assert proj_res.claude.mode == "symlink"
    claude_link = cwd / ".claude" / "skills" / "metabrowser"
    assert claude_link.is_symlink()
    assert Path(os.readlink(claude_link)) == CLAUDE_RELATIVE_LINK_TARGET
    assert claude_link.resolve() == proj_res.path.resolve()

    # Re-running with --claude is idempotent.
    proj_again = install_skill(is_project=True, claude=True, home=home, cwd=cwd)
    assert proj_again.action == "unchanged"
    assert proj_again.claude is not None
    assert proj_again.claude.action == "unchanged"

    # --claude falls back to atomic copy when os.symlink is unavailable.
    def deny_symlink(_src: str | Path, _dst: Path) -> None:
        raise OSError("symlinks disabled")

    global_copy = install_skill(
        is_global=True,
        claude=True,
        home=home,
        cwd=cwd,
        symlink_fn=deny_symlink,
    )
    assert global_copy.claude is not None
    assert global_copy.claude.mode == "copy"
    assert global_copy.claude.action == "installed"
    claude_global = home / ".claude" / "skills" / "metabrowser"
    assert claude_global.is_dir() and not claude_global.is_symlink()
    assert (claude_global / SKILL_ENTRY_FILE).is_file()

    # --dir installs into <dir>/metabrowser.
    dir_res = install_skill(directory=custom, home=home, cwd=cwd)
    assert dir_res.scope == "dir"
    assert dir_res.path == custom / "metabrowser"
    assert (dir_res.path / SKILL_ENTRY_FILE).is_file()

    # --dir cannot be combined with --claude or another scope.
    with pytest.raises(CLIError, match="--claude"):
        install_skill(directory=custom, claude=True, home=home, cwd=cwd)
    with pytest.raises(CLIError, match="at most one"):
        install_skill(is_global=True, is_project=True, home=home, cwd=cwd)


# ── Ownership safety for install and uninstall ────────────────────


def test_ownership_safety_refuses_foreign_directories_and_symlinks(tmp_path: Path) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    home.mkdir()
    cwd.mkdir()

    # Arbitrary non-metabrowser directory at global target.
    foreign = home / ".agents" / "skills" / "metabrowser"
    foreign.mkdir(parents=True)
    (foreign / "notes.txt").write_text("user data\n", encoding="utf-8")

    with pytest.raises(CLIError, match="refusing to replace"):
        install_skill(is_global=True, home=home, cwd=cwd)
    with pytest.raises(CLIError, match="refusing to uninstall"):
        uninstall_skill(is_global=True, home=home, cwd=cwd)
    assert (foreign / "notes.txt").read_text(encoding="utf-8") == "user data\n"

    # Directory containing another skill's SKILL.md is also refused.
    other_skill = cwd / ".agents" / "skills" / "metabrowser"
    other_skill.mkdir(parents=True)
    (other_skill / SKILL_ENTRY_FILE).write_text(
        "---\nname: something-else\ndescription: Another skill\n---\n# Other\n",
        encoding="utf-8",
    )
    with pytest.raises(CLIError, match="refusing to replace"):
        install_skill(is_project=True, home=home, cwd=cwd)
    with pytest.raises(CLIError, match="refusing to uninstall"):
        uninstall_skill(is_project=True, home=home, cwd=cwd)

    # Foreign symlink at .claude/skills/metabrowser is refused.
    real_other = tmp_path / "elsewhere"
    real_other.mkdir()
    foreign_claude = cwd / ".claude" / "skills" / "metabrowser"
    foreign_claude.parent.mkdir(parents=True)
    os.symlink(real_other, foreign_claude)
    # Remove foreign project dir so primary install succeeds; --claude must refuse foreign link.
    (other_skill / SKILL_ENTRY_FILE).unlink()
    other_skill.rmdir()
    with pytest.raises(CLIError, match="refusing to replace symbolic link"):
        install_skill(is_project=True, claude=True, home=home, cwd=cwd)
    with pytest.raises(CLIError, match="refusing to uninstall symbolic link"):
        uninstall_skill(is_project=True, claude=True, home=home, cwd=cwd)
    # Primary dir must still be intact because uninstall checks all ownership up front.
    assert (cwd / ".agents" / "skills" / "metabrowser" / SKILL_ENTRY_FILE).is_file()


# ── Status, show, uninstall, and CLI flag validation ──────────────


def test_status_reports_not_installed_current_outdated_and_claude(tmp_path: Path) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    home.mkdir()
    cwd.mkdir()

    before = skill_status(home=home, cwd=cwd)
    assert [loc.scope for loc in before.locations] == ["global", "project"]
    assert all(loc.status == "not_installed" for loc in before.locations)

    install_skill(is_global=True, home=home, cwd=cwd)
    install_skill(is_project=True, claude=True, home=home, cwd=cwd)

    current = skill_status(home=home, cwd=cwd)
    by_scope = {loc.scope: loc for loc in current.locations}
    assert by_scope["global"].status == "current"
    assert by_scope["project"].status == "current"
    assert by_scope["claude_project"].status == "current"
    assert by_scope["claude_project"].is_symlink is True

    # Mutate installed project SKILL.md -> project and claude_project both become outdated.
    (cwd / ".agents" / "skills" / "metabrowser" / SKILL_ENTRY_FILE).write_text(
        "---\nname: metabrowser\ndescription: Outdated\n---\n# Old\n",
        encoding="utf-8",
    )
    stale = skill_status(home=home, cwd=cwd)
    stale_by_scope = {loc.scope: loc for loc in stale.locations}
    assert stale_by_scope["global"].status == "current"
    assert stale_by_scope["project"].status == "outdated"
    assert stale_by_scope["claude_project"].status == "outdated"

    # Uninstall cleans both project dir and claude link cleanly.
    removed = uninstall_skill(is_project=True, claude=True, home=home, cwd=cwd)
    assert removed.action == "uninstalled"
    assert removed.claude is not None and removed.claude.action == "uninstalled"
    assert not (cwd / ".agents" / "skills" / "metabrowser").exists()
    assert not (cwd / ".claude" / "skills" / "metabrowser").is_symlink()

    # Second uninstall is idempotent.
    again = uninstall_skill(is_project=True, claude=True, home=home, cwd=cwd)
    assert again.action == "not_installed"
    assert again.claude is not None and again.claude.action == "not_installed"


def test_show_and_cli_round_trip(tmp_path: Path) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    home.mkdir()
    cwd.mkdir()
    env = {"HOME": str(home)}

    # `metab skill show` matches repository SKILL.md verbatim.
    bundle, text = show_skill_markdown()
    assert text == (REPO_SKILL_DIR / SKILL_ENTRY_FILE).read_text(encoding="utf-8")

    show_res = _invoke(["skill", "show"], env=env, cwd=cwd)
    assert show_res.exit_code == 0
    assert show_res.stdout == text

    show_json = _invoke(["skill", "show", "--json"], env=env, cwd=cwd)
    assert show_json.exit_code == 0
    payload = json.loads(show_json.stdout)
    assert payload["digest"] == bundle.digest
    assert payload["content"] == text

    # Storage flags are rejected cleanly with exit code 2.
    for bad in (
        ["skill", "status", "--cache-dir", str(tmp_path)],
        ["skill", "status", "--config-dir", str(tmp_path)],
        ["skill", "install", "--global", "--project"],
        ["skill", "install", "--dir", str(tmp_path), "--claude"],
        ["skill", "uninstall", "--global", "--project"],
    ):
        res = _invoke(bad, env=env, cwd=cwd)
        assert res.exit_code == 2, f"{bad!r} -> {res.exit_code}: {res.output}"

    # End-to-end install -> status -> uninstall via CLI.
    inst = _invoke(["skill", "install", "--project", "--json"], env=env, cwd=cwd)
    assert inst.exit_code == 0, inst.output
    assert json.loads(inst.stdout)["action"] == "installed"

    st = _invoke(["skill", "status", "--json"], env=env, cwd=cwd)
    assert st.exit_code == 0
    locs = {item["scope"]: item["status"] for item in json.loads(st.stdout)["locations"]}
    assert locs == {"global": "not_installed", "project": "current"}

    uninst = _invoke(["skill", "uninstall", "--project", "--json"], env=env, cwd=cwd)
    assert uninst.exit_code == 0
    assert json.loads(uninst.stdout)["action"] == "uninstalled"


# ── Doctor advisory skill-staleness check ─────────────────────────


def test_doctor_skill_check_omits_when_absent_and_warns_when_outdated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    home.mkdir()
    cwd.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(tmp_path / "state"))

    # Absent: omitted so doctor stays quiet when no skill is installed.
    assert skill_check() is None
    open_in = DoctorOpenIn(
        {"value": "browser", "source": "environment", "present_browser": True, "app": None},
        "open_in browser (environment)",
        (),
        (),
    )
    absent_ids = [
        check.id for check in doctor_checks(plugin_count=1, plugin_problems=(), open_in=open_in)
    ]
    assert "skill" not in absent_ids

    # Current global skill -> ok.
    install_skill(is_global=True, home=home, cwd=cwd)
    ok_check = skill_check()
    assert ok_check is not None
    assert ok_check.id == "skill"
    assert ok_check.state == "ok"
    assert ok_check.remedy is None

    # Outdated global skill -> warning with `metab skill install --global`.
    (home / ".agents" / "skills" / "metabrowser" / SKILL_ENTRY_FILE).write_text(
        "---\nname: metabrowser\ndescription: Old global\n---\n# Old\n",
        encoding="utf-8",
    )
    stale_global = skill_check()
    assert stale_global is not None
    assert stale_global.state == "warning"
    assert stale_global.remedy is not None
    assert stale_global.remedy.command == "metab skill install --global"

    # Included in doctor_checks() without turning into a failing problem.
    checks = doctor_checks(plugin_count=1, plugin_problems=(), open_in=open_in)
    doc_skill = next(check for check in checks if check.id == "skill")
    assert doc_skill.state == "warning"
    assert doc_skill.problem is None

    # Bring global up to date and make project outdated -> recommends --project.
    install_skill(is_global=True, home=home, cwd=cwd)
    install_skill(is_project=True, home=home, cwd=cwd)
    (cwd / ".agents" / "skills" / "metabrowser" / SKILL_ENTRY_FILE).write_text(
        "---\nname: metabrowser\ndescription: Old project\n---\n# Old\n",
        encoding="utf-8",
    )
    stale_project = skill_check()
    assert stale_project is not None
    assert stale_project.state == "warning"
    assert stale_project.remedy is not None
    assert stale_project.remedy.command == "metab skill install --project"
