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
    # Remove foreign project dir and test that --claude preflight refuses before modifying primary.
    (other_skill / SKILL_ENTRY_FILE).unlink()
    other_skill.rmdir()
    with pytest.raises(CLIError, match="refusing to replace symbolic link"):
        install_skill(is_project=True, claude=True, home=home, cwd=cwd)
    assert not (cwd / ".agents" / "skills" / "metabrowser").exists()

    # Now install primary without --claude; uninstall --claude must refuse the foreign link
    # and leave the primary dir intact because ownership checks run up front.
    install_skill(is_project=True, home=home, cwd=cwd)
    with pytest.raises(CLIError, match="refusing to uninstall symbolic link"):
        uninstall_skill(is_project=True, claude=True, home=home, cwd=cwd)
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

    # Install an older managed bundle at project scope -> both project and claude_project are outdated.
    older = _sample_bundle(body="# Old managed release\n")
    install_skill(is_project=True, claude=True, home=home, cwd=cwd, bundle=older)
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

    # Absent: calm `info` check with global install remedy (no warning or exit-code failure).
    absent_check = skill_check()
    assert absent_check.id == "skill"
    assert absent_check.state == "info"
    assert absent_check.problem is None
    assert absent_check.remedy is not None
    assert absent_check.remedy.command == "metab skill install --global"
    open_in = DoctorOpenIn(
        {"value": "browser", "source": "environment", "present_browser": True, "app": None},
        "open_in browser (environment)",
        (),
        (),
    )
    absent_checks = doctor_checks(plugin_count=1, plugin_problems=(), open_in=open_in)
    doc_absent_skill = next(check for check in absent_checks if check.id == "skill")
    assert doc_absent_skill.state == "info"
    assert doc_absent_skill.problem is None

    # Current global skill -> ok.
    install_skill(is_global=True, home=home, cwd=cwd)
    ok_check = skill_check()
    assert ok_check is not None
    assert ok_check.id == "skill"
    assert ok_check.state == "ok"
    assert ok_check.remedy is None

    # Outdated global managed skill -> warning with `metab skill install --global`.
    older = _sample_bundle(body="# Old managed release\n")
    install_skill(is_global=True, home=home, cwd=cwd, bundle=older)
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
    install_skill(is_project=True, home=home, cwd=cwd, bundle=older)
    stale_project = skill_check()
    assert stale_project is not None
    assert stale_project.state == "warning"
    assert stale_project.remedy is not None
    assert stale_project.remedy.command == "metab skill install --project"

    # Both global and project outdated -> reports both scopes and mentions --project too.
    install_skill(is_global=True, home=home, cwd=cwd, bundle=older)
    stale_both = skill_check()
    assert stale_both is not None
    assert stale_both.state == "warning"
    assert "global and project" in stale_both.summary
    assert stale_both.remedy is not None
    assert stale_both.remedy.command == "metab skill install --global"
    assert "metab skill install --project" in stale_both.remedy.text


# ── Review invariants: symlinks, deduplication, preflight, traversal, OSError ──


def test_primary_scope_symlink_is_unmanaged_and_not_recommended_by_doctor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    source = tmp_path / "external-skill"
    home.mkdir()
    cwd.mkdir()
    source.mkdir()
    (source / SKILL_ENTRY_FILE).write_text(
        "---\nname: metabrowser\ndescription: External symlinked copy\n---\n# External\n",
        encoding="utf-8",
    )
    (source / "agents").mkdir()
    (source / OPENAI_AGENT_FILE).write_text(
        'interface:\n  display_name: "Metabrowser"\n  short_description: "External"\n',
        encoding="utf-8",
    )

    global_link = home / ".agents" / "skills" / "metabrowser"
    global_link.parent.mkdir(parents=True)
    os.symlink(source, global_link)

    report = skill_status(home=home, cwd=cwd)
    global_loc = next(loc for loc in report.locations if loc.scope == "global")
    assert global_loc.status == "unmanaged"
    assert global_loc.is_symlink is True
    assert global_loc.symlink_target == str(source)
    assert global_loc.detail == "target is a symbolic link, not a managed skill directory"

    # Doctor must not recommend `metab skill install` for a symlink `install` refuses.
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(cwd)
    unmanaged_check = skill_check()
    assert unmanaged_check.state == "info"
    assert unmanaged_check.problem is None
    assert unmanaged_check.remedy is not None
    assert unmanaged_check.remedy.command == "metab skill status"


def test_status_and_doctor_deduplicate_when_cwd_equals_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    install_skill(is_global=True, claude=True, home=home, cwd=home)

    report = skill_status(home=home, cwd=home)
    scopes = [loc.scope for loc in report.locations]
    assert scopes == ["global", "claude_global"]

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(home)
    check = skill_check()
    assert check is not None
    assert check.state == "ok"
    assert "global" in check.summary
    assert "project" not in check.summary

    # Outdated copy when cwd == home reports only global, not "global and project".
    install_skill(is_global=True, home=home, cwd=home, bundle=_sample_bundle(body="# Old\n"))
    stale = skill_check()
    assert stale is not None
    assert stale.state == "warning"
    assert "project" not in stale.summary
    assert stale.remedy is not None
    assert stale.remedy.command == "metab skill install --global"


def test_install_claude_preflight_refusal_leaves_primary_untouched(tmp_path: Path) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    elsewhere = tmp_path / "elsewhere"
    home.mkdir()
    cwd.mkdir()
    elsewhere.mkdir()

    # Case 1: foreign symlink at .claude/skills/metabrowser while primary does not exist yet.
    foreign_link = cwd / ".claude" / "skills" / "metabrowser"
    foreign_link.parent.mkdir(parents=True)
    os.symlink(elsewhere, foreign_link)

    with pytest.raises(CLIError, match="refusing to replace symbolic link"):
        install_skill(is_project=True, claude=True, home=home, cwd=cwd)
    assert not (cwd / ".agents" / "skills" / "metabrowser").exists()

    # Case 2: foreign non-metabrowser directory at .claude/skills/metabrowser while primary exists.
    foreign_link.unlink()
    v1 = _sample_bundle(body="# Existing V1\n")
    v2 = _sample_bundle(body="# New V2\n")
    install_skill(is_project=True, home=home, cwd=cwd, bundle=v1)
    foreign_dir = cwd / ".claude" / "skills" / "metabrowser"
    foreign_dir.mkdir(parents=True)
    (foreign_dir / "custom.txt").write_text("keep me\n", encoding="utf-8")

    with pytest.raises(CLIError, match="refusing to replace"):
        install_skill(is_project=True, claude=True, home=home, cwd=cwd, bundle=v2)
    # Primary stayed at v1 because preflight ran before publishing.
    primary = cwd / ".agents" / "skills" / "metabrowser"
    assert compute_bundle_digest(validate_skill_tree(primary)) == v1.digest


def test_stage_bundle_rejects_path_traversal_and_absolute_keys(tmp_path: Path) -> None:
    from metabrowser.cli.skill import _stage_bundle

    base = _sample_bundle()
    for bad_key in (
        "../escape.txt",
        "references/../../escape.txt",
        "/abs/escape.txt",
        "\\win\\path.txt",
        "a\\b.txt",
        "",
        "./SKILL.md",
        "references//file.md",
        "C:drive.txt",
    ):
        bad_files = {**base.files, bad_key: b"bad"}
        bad_bundle = SkillBundle(
            name="metabrowser",
            version="0.99.0",
            files=bad_files,
            digest=compute_bundle_digest(bad_files),
        )
        with pytest.raises(CLIError, match="invalid relative path"):
            _stage_bundle(tmp_path, bad_bundle, "metabrowser")
    # Nothing leaked into tmp_path.
    assert list(tmp_path.iterdir()) == []


def test_symlinked_claude_dotfiles_dir_resolves_and_passes_target_is_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    dotfiles_claude = tmp_path / "dotfiles" / "claude"
    home.mkdir()
    cwd.mkdir()
    dotfiles_claude.mkdir(parents=True)
    os.symlink(dotfiles_claude, home / ".claude")

    seen_kwargs: list[dict[str, object]] = []
    real_symlink = os.symlink

    def spy_symlink(src: str | Path, dst: Path, **kwargs: object) -> None:
        seen_kwargs.append(dict(kwargs))
        real_symlink(src, dst, target_is_directory=bool(kwargs.get("target_is_directory", False)))

    monkeypatch.setattr("metabrowser.cli.skill.os.symlink", spy_symlink)

    res = install_skill(is_global=True, claude=True, home=home, cwd=cwd)
    assert res.claude is not None
    assert res.claude.mode == "symlink"
    assert res.claude.action == "installed"
    assert seen_kwargs == [{"target_is_directory": True}]

    claude_link = home / ".claude" / "skills" / "metabrowser"
    assert claude_link.is_symlink()
    assert claude_link.resolve() == res.path.resolve()

    # Status recognizes the symlink as current and managed, and uninstall cleans it safely.
    st = skill_status(home=home, cwd=cwd)
    by_scope = {loc.scope: loc for loc in st.locations}
    assert by_scope["claude_global"].status == "current"

    removed = uninstall_skill(is_global=True, claude=True, home=home, cwd=cwd)
    assert removed.claude is not None and removed.claude.action == "uninstalled"
    assert not claude_link.is_symlink()


def test_broken_claude_symlink_copy_fallback_reports_updated(tmp_path: Path) -> None:
    from metabrowser.cli.skill import _install_claude_target

    cwd = tmp_path / "repo"
    cwd.mkdir()
    primary_target = cwd / ".agents" / "skills" / "metabrowser"
    claude_link = cwd / ".claude" / "skills" / "metabrowser"
    claude_link.parent.mkdir(parents=True)
    os.symlink(CLAUDE_RELATIVE_LINK_TARGET, claude_link)
    assert claude_link.is_symlink() and not claude_link.exists()

    def deny_symlink(_src: str | Path, _dst: Path) -> None:
        raise OSError("symlinks unsupported")

    res = _install_claude_target(
        _sample_bundle(),
        primary_target,
        claude_link,
        symlink_fn=deny_symlink,
    )
    assert res.mode == "copy"
    assert res.action == "updated"
    assert claude_link.is_dir() and not claude_link.is_symlink()


def test_oserror_wrapped_as_cli_error_and_safe_in_status_and_doctor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    home.mkdir()
    cwd.mkdir()

    install_skill(is_project=True, home=home, cwd=cwd)
    target = cwd / ".agents" / "skills" / "metabrowser"

    # Simulated PermissionError during uninstall raises CLIError, not raw OSError.
    def deny_rmtree(_path: object, *_args: object, **_kwargs: object) -> None:
        raise PermissionError("denied")

    monkeypatch.setattr("metabrowser.cli.skill.shutil.rmtree", deny_rmtree)
    with pytest.raises(CLIError, match="failed to remove skill"):
        uninstall_skill(is_project=True, home=home, cwd=cwd)

    # Simulated PermissionError during validate_skill_tree read_bytes raises CLIError
    # and never crashes status or doctor.
    real_read_bytes = Path.read_bytes

    def deny_openai_read(self: Path) -> bytes:
        if self == target / OPENAI_AGENT_FILE:
            raise PermissionError("unreadable")
        return real_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", deny_openai_read)
    with pytest.raises(CLIError, match="could not read skill file"):
        validate_skill_tree(target)

    st = skill_status(home=home, cwd=cwd)
    proj = next(loc for loc in st.locations if loc.scope == "project")
    assert proj.status == "modified"
    assert proj.detail is not None and "could not read skill file" in proj.detail

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(cwd)
    check = skill_check()
    assert check is not None
    assert check.state == "warning"


def test_relative_dir_resolves_against_cwd_and_status_sanitizes_terminal_text(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    home.mkdir()
    cwd.mkdir()

    # Relative --dir resolves against cwd.
    rel_res = install_skill(directory=Path("custom/skills"), home=home, cwd=cwd)
    assert rel_res.scope == "dir"
    assert rel_res.path == cwd / "custom" / "skills" / "metabrowser"
    assert (rel_res.path / SKILL_ENTRY_FILE).is_file()

    # Control / bidi characters in symlink targets are escaped in text output.
    evil_target = tmp_path / "evil\x1b[31m\u202eskill"
    evil_target.mkdir()
    bad_link = cwd / ".agents" / "skills" / "metabrowser"
    bad_link.parent.mkdir(parents=True)
    os.symlink(evil_target, bad_link)

    res = _invoke(["skill", "status"], env={"HOME": str(home)}, cwd=cwd)
    assert res.exit_code == 0
    assert "\x1b[" not in res.stdout
    assert "\u202e" not in res.stdout


# ── Review A invariants: manifest protection, shared dirs, stale Claude copies ──


def test_local_modifications_and_extra_files_protected_until_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from metabrowser.cli.skill import SKILL_MANIFEST_FILE

    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    home.mkdir()
    cwd.mkdir()

    installed = install_skill(is_project=True, home=home, cwd=cwd)
    target = installed.path
    assert (target / SKILL_MANIFEST_FILE).is_file()

    # 1. Extra untracked file (team-notes.md) protects both install and uninstall.
    notes = target / "team-notes.md"
    notes.write_text("do not lose my team notes\n", encoding="utf-8")

    st = skill_status(home=home, cwd=cwd)
    proj = next(loc for loc in st.locations if loc.scope == "project")
    assert proj.status == "modified"
    assert proj.detail is not None and "team-notes.md" in proj.detail

    with pytest.raises(CLIError, match="team-notes.md"):
        install_skill(is_project=True, home=home, cwd=cwd)
    with pytest.raises(CLIError, match="team-notes.md"):
        uninstall_skill(is_project=True, home=home, cwd=cwd)
    assert notes.read_text(encoding="utf-8") == "do not lose my team notes\n"

    # Doctor warns about local modifications and recommends `metab skill status` (not overwrite).
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(cwd)
    doc_check = skill_check()
    assert doc_check is not None
    assert doc_check.state == "warning"
    assert "local modifications" in doc_check.summary
    assert doc_check.remedy is not None
    assert doc_check.remedy.command == "metab skill status"

    # 2. Edited managed file (SKILL.md) also protects both install and uninstall.
    notes.unlink()
    (target / SKILL_ENTRY_FILE).write_text(
        "---\nname: metabrowser\ndescription: Locally customized\n---\n# Custom\n",
        encoding="utf-8",
    )
    with pytest.raises(CLIError, match="modified SKILL.md"):
        install_skill(is_project=True, home=home, cwd=cwd)
    with pytest.raises(CLIError, match="modified SKILL.md"):
        uninstall_skill(is_project=True, home=home, cwd=cwd)

    # --force overwrites cleanly and restores intact manifest state.
    forced_install = install_skill(is_project=True, force=True, home=home, cwd=cwd)
    assert forced_install.action == "updated"
    assert (
        next(
            loc for loc in skill_status(home=home, cwd=cwd).locations if loc.scope == "project"
        ).status
        == "current"
    )

    # Re-add team-notes.md and verify `uninstall --force` removes cleanly.
    notes.write_text("ephemeral\n", encoding="utf-8")
    forced_uninstall = uninstall_skill(is_project=True, force=True, home=home, cwd=cwd)
    assert forced_uninstall.action == "uninstalled"
    assert not target.exists()


def test_manual_unowned_same_name_skill_and_future_manifest_safety(tmp_path: Path) -> None:
    from metabrowser.cli.skill import SKILL_MANIFEST_FILE

    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    home.mkdir()
    cwd.mkdir()

    # Handwritten same-name skill with no manifest receipt.
    manual = cwd / ".agents" / "skills" / "metabrowser"
    manual.mkdir(parents=True)
    (manual / SKILL_ENTRY_FILE).write_text(
        "---\nname: metabrowser\ndescription: Handwritten local skill\n---\n# Handwritten\n",
        encoding="utf-8",
    )
    (manual / "custom-notes.md").write_text("handwritten notes\n", encoding="utf-8")

    st = skill_status(home=home, cwd=cwd)
    proj = next(loc for loc in st.locations if loc.scope == "project")
    assert proj.status == "unmanaged"
    assert proj.detail is not None and SKILL_MANIFEST_FILE in proj.detail

    with pytest.raises(CLIError, match="--force"):
        install_skill(is_project=True, home=home, cwd=cwd)
    with pytest.raises(CLIError, match="--force"):
        uninstall_skill(is_project=True, home=home, cwd=cwd)
    assert (manual / "custom-notes.md").is_file()

    # Explicit --force replaces the manual same-name skill and installs a managed receipt.
    replaced = install_skill(is_project=True, force=True, home=home, cwd=cwd)
    assert replaced.action == "updated"
    assert (manual / SKILL_MANIFEST_FILE).is_file()
    assert not (manual / "custom-notes.md").exists()

    # Manual same-name skill can also be removed with explicit --force.
    (manual / SKILL_MANIFEST_FILE).unlink()
    with pytest.raises(CLIError, match="--force"):
        uninstall_skill(is_project=True, home=home, cwd=cwd)
    removed = uninstall_skill(is_project=True, force=True, home=home, cwd=cwd)
    assert removed.action == "uninstalled"
    assert not manual.exists()

    # Unrelated non-skill directory is refused EVEN with --force.
    unrelated = home / ".agents" / "skills" / "metabrowser"
    unrelated.mkdir(parents=True)
    (unrelated / "important.txt").write_text("keep\n", encoding="utf-8")
    with pytest.raises(CLIError, match="refusing to replace"):
        install_skill(is_global=True, force=True, home=home, cwd=cwd)
    with pytest.raises(CLIError, match="refusing to uninstall"):
        uninstall_skill(is_global=True, force=True, home=home, cwd=cwd)
    assert (unrelated / "important.txt").read_text(encoding="utf-8") == "keep\n"

    # Newer unknown manifest schema_version is refused EVEN with --force.
    install_skill(is_project=True, home=home, cwd=cwd)
    (manual / SKILL_MANIFEST_FILE).write_text(
        json.dumps({"schema_version": 99, "skill": "metabrowser", "files": {}}),
        encoding="utf-8",
    )
    with pytest.raises(CLIError, match="newer schema_version 99"):
        install_skill(is_project=True, force=True, home=home, cwd=cwd)
    with pytest.raises(CLIError, match="newer schema_version 99"):
        uninstall_skill(is_project=True, force=True, home=home, cwd=cwd)


@pytest.mark.parametrize("link_level", ["skills", "dotclaude"])
def test_shared_claude_skills_directory_install_status_and_uninstall(
    tmp_path: Path, link_level: str
) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    home.mkdir()
    cwd.mkdir()

    agents_skills = home / ".agents" / "skills"
    agents_skills.mkdir(parents=True)
    if link_level == "skills":
        (home / ".claude").mkdir(parents=True)
        os.symlink(agents_skills, home / ".claude" / "skills")
    else:
        os.symlink(home / ".agents", home / ".claude")

    first = install_skill(is_global=True, claude=True, home=home, cwd=cwd)
    assert first.action == "installed"
    assert first.claude is not None
    assert first.claude.mode == "shared"
    assert first.claude.action == "installed"
    # Primary directory is a real directory with intact files, NOT a self-referential symlink!
    assert first.path.is_dir() and not first.path.is_symlink()
    assert (first.path / SKILL_ENTRY_FILE).is_file()
    assert (home / ".claude" / "skills" / "metabrowser" / SKILL_ENTRY_FILE).is_file()

    # Repeat install is idempotent and preserves the shared directory.
    second = install_skill(is_global=True, claude=True, home=home, cwd=cwd)
    assert second.action == "unchanged"
    assert second.claude is not None
    assert second.claude.mode == "shared"
    assert second.claude.action == "unchanged"
    assert (first.path / SKILL_ENTRY_FILE).is_file()

    # Status reports the shared directory once (no duplicate claude_global entry).
    st = skill_status(home=home, cwd=cwd)
    assert [loc.scope for loc in st.locations] == ["global", "project"]
    assert st.locations[0].status == "current"

    # Uninstall deletes the shared directory once cleanly without double-delete failure.
    removed = uninstall_skill(is_global=True, claude=True, home=home, cwd=cwd)
    assert removed.action == "uninstalled"
    assert removed.claude is not None
    assert removed.claude.mode == "shared"
    assert removed.claude.action == "uninstalled"
    assert not first.path.exists()

    # Repeat uninstall is idempotent.
    again = uninstall_skill(is_global=True, claude=True, home=home, cwd=cwd)
    assert again.action == "not_installed"
    assert again.claude is not None and again.claude.action == "not_installed"


def test_doctor_detects_stale_independent_claude_copy_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    home.mkdir()
    cwd.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(cwd)

    def deny_symlink(_src: str | Path, _dst: Path) -> None:
        raise OSError("symlinks unsupported")

    older = _sample_bundle(body="# Older release\n")
    # Install older version to global + independent Claude copy fallback.
    install_skill(
        is_global=True, claude=True, home=home, cwd=cwd, bundle=older, symlink_fn=deny_symlink
    )
    # Refresh ONLY primary global (leaving claude_global copy outdated).
    install_skill(is_global=True, home=home, cwd=cwd)

    check = skill_check()
    assert check is not None
    assert check.state == "warning"
    assert "claude_global" in check.summary
    assert check.remedy is not None
    assert check.remedy.command == "metab skill install --global --claude"

    # Refresh global with --claude (copy fallback) -> doctor becomes ok.
    install_skill(is_global=True, claude=True, home=home, cwd=cwd, symlink_fn=deny_symlink)
    ok_check = skill_check()
    assert ok_check is not None
    assert ok_check.state == "ok"

    # Same for stale independent project Claude copy fallback -> recommends --project --claude.
    install_skill(
        is_project=True, claude=True, home=home, cwd=cwd, bundle=older, symlink_fn=deny_symlink
    )
    install_skill(is_project=True, home=home, cwd=cwd)
    proj_check = skill_check()
    assert proj_check is not None
    assert proj_check.state == "warning"
    assert "claude_project" in proj_check.summary
    assert proj_check.remedy is not None
    assert proj_check.remedy.command == "metab skill install --project --claude"
