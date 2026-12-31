"""Tests for ``devtools/release_plan.py``."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from click.testing import CliRunner

from devtools.release_plan import (
    MANIFEST_NAME,
    ReleaseError,
    classify_pypi_state,
    validate_rehearsal,
    validate_tag,
    verify_manifest,
    write_evidence,
    write_manifest,
)
from metabrowser.cli.app import create_cli
from tests.required_tools import require_git


def _git(repo: Path, *args: str) -> str:
    require_git()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        {
            "GIT_AUTHOR_NAME": "Fixture",
            "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_NAME": "Fixture",
            "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
    )
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout.strip()


def _init_release_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / "pyproject.toml").write_text('[project]\nname = "metabrowser"\n', encoding="utf-8")
    (repo / "changelog.d").mkdir()
    (repo / "changelog.d" / "README.md").write_text("# Queue\n", encoding="utf-8")
    (repo / "README.md").write_text("Use `uvx metabrowser@latest`.\n", encoding="utf-8")
    for name in ("skills/metabrowser/SKILL.md", "docs/guide-installation.md"):
        (repo / name).parent.mkdir(parents=True)
        (repo / name).write_text("Install from PyPI.")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "initial release commit")
    _git(repo, "tag", "v0.19.0")
    sha = _git(repo, "rev-parse", "HEAD")
    return repo, sha


def test_validate_tag_accepts_clean_semver_release(tmp_path: Path) -> None:
    repo, sha = _init_release_repo(tmp_path)
    out = validate_tag(
        commit_sha=sha, tag="v0.19.0", root=repo, main_ref="main", actual_version="0.19.0"
    )
    assert out == {"tag": "v0.19.0", "version": "0.19.0", "commit_sha": sha}


def test_release_refuses_a_tag_moved_since_the_event(tmp_path: Path) -> None:
    repo, sha = _init_release_repo(tmp_path)
    _git(repo, "commit", "--allow-empty", "-qm", "other commit")
    with pytest.raises(ReleaseError, match="checkout"):
        validate_tag(
            commit_sha=sha, tag="v0.19.0", root=repo, main_ref="main", actual_version="0.19.0"
        )
    _git(repo, "tag", "-f", "v0.19.0")
    _git(repo, "checkout", "-q", "--detach", sha)
    with pytest.raises(ReleaseError, match="resolves to"):
        validate_tag(
            commit_sha=sha, tag="v0.19.0", root=repo, main_ref="main", actual_version="0.19.0"
        )


def test_validate_tag_rejects_bad_tag_mismatch_sources_fragments_and_stale_pins(
    tmp_path: Path,
) -> None:
    repo, sha = _init_release_repo(tmp_path)

    with pytest.raises(ReleaseError, match="non-semver"):
        validate_tag(
            commit_sha=sha, tag="macos-v0.19.0", root=repo, main_ref="main", actual_version="0.19.0"
        )

    with pytest.raises(ReleaseError, match="version mismatch"):
        validate_tag(
            commit_sha=sha, tag="v0.19.0", root=repo, main_ref="main", actual_version="0.18.0"
        )

    # Leftover changelog fragment fails closed.
    (repo / "changelog.d" / "mb-1234.md").write_text("- pending\n", encoding="utf-8")
    with pytest.raises(ReleaseError, match="unreleased fragments"):
        validate_tag(
            commit_sha=sha, tag="v0.19.0", root=repo, main_ref="main", actual_version="0.19.0"
        )
    (repo / "changelog.d" / "mb-1234.md").unlink()

    def commit_candidate() -> str:
        _git(repo, "commit", "-qam", "candidate")
        _git(repo, "tag", "-f", "v0.19.0")
        return _git(repo, "rev-parse", "HEAD")

    # [tool.uv.sources] set fails closed.
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "metabrowser"\n[tool.uv.sources]\nkpress = { path = "../kpress" }\n',
        encoding="utf-8",
    )
    sha = commit_candidate()
    with pytest.raises(ReleaseError, match=r"\[tool\.uv\.sources\]"):
        validate_tag(
            commit_sha=sha, tag="v0.19.0", root=repo, main_ref="main", actual_version="0.19.0"
        )
    (repo / "pyproject.toml").write_text('[project]\nname = "metabrowser"\n', encoding="utf-8")

    # Stale doc pin fails closed.
    (repo / "README.md").write_text("Install metabrowser==0.17.0.\n", encoding="utf-8")
    sha = commit_candidate()
    with pytest.raises(ReleaseError, match="stale documented version pins"):
        validate_tag(
            commit_sha=sha, tag="v0.19.0", root=repo, main_ref="main", actual_version="0.19.0"
        )


def test_validate_rehearsal_requires_full_sha_on_main(tmp_path: Path) -> None:
    repo, sha = _init_release_repo(tmp_path)
    assert validate_rehearsal(commit_sha=sha, root=repo, main_ref="main") == {"commit_sha": sha}

    with pytest.raises(ReleaseError, match="full 40-character"):
        validate_rehearsal(commit_sha=sha[:7], root=repo, main_ref="main")

    _git(repo, "checkout", "-qb", "side")
    (repo / "README.md").write_text("side\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "side commit")
    side_sha = _git(repo, "rev-parse", "HEAD")
    with pytest.raises(ReleaseError, match="not an ancestor"):
        validate_rehearsal(commit_sha=side_sha, root=repo, main_ref="main")


@pytest.mark.parametrize(
    ("name", "text", "failure"),
    [
        ("README.md", "Install metabrowser==0.17.0", "stale documented"),
        ("pyproject.toml", '[tool.uv.sources]\nexample = { path = "../example" }', "uv.sources"),
    ],
)
def test_rehearsal_checks_the_input_commit_even_when_dispatch_head_differs(
    tmp_path: Path, name: str, text: str, failure: str
) -> None:
    repo, clean = _init_release_repo(tmp_path)
    (repo / name).write_text(text)
    _git(repo, "commit", "-qam", "bad candidate")
    bad = _git(repo, "rev-parse", "HEAD")
    validate_rehearsal(commit_sha=clean, root=repo, main_ref="main")
    _git(repo, "checkout", "-q", "--detach", clean)
    with pytest.raises(ReleaseError, match=failure):
        validate_rehearsal(commit_sha=bad, root=repo, main_ref="main")


def test_manifest_write_verify_tamper_and_evidence(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = dist / "metabrowser-0.19.0-py3-none-any.whl"
    sdist = dist / "metabrowser-0.19.0.tar.gz"
    wheel.write_bytes(b"wheel-bytes")
    sdist.write_bytes(b"sdist-bytes")

    manifest = write_manifest(
        dist_dir=dist,
        commit_sha="a" * 40,
        tag="v0.19.0",
        version="0.19.0",
        mode="release",
    )
    assert len(cast("list[object]", manifest["artifacts"])) == 2
    assert (dist / "SHA256SUMS").is_file()
    verified = verify_manifest(dist)
    assert verified["version"] == "0.19.0"

    # Separate evidence record writes cleanly without altering dist/.
    evidence_path = tmp_path / "evidence" / "release-evidence.json"
    evidence = write_evidence(
        manifest_path=dist / MANIFEST_NAME,
        output_path=evidence_path,
        mode="release",
        pypi_state="absent",
        probes=["metab --help"],
    )
    assert evidence["version"] == "0.19.0"
    assert json.loads(evidence_path.read_text(encoding="utf-8"))["pypi_state"] == "absent"

    # Extra unexpected distribution fails closed.
    extra = dist / "metabrowser-0.19.0-extra.whl"
    extra.write_bytes(b"extra")
    with pytest.raises(ReleaseError, match="unexpected distribution file"):
        verify_manifest(dist)
    extra.unlink()

    # Tampered bytes fail closed.
    wheel.write_bytes(b"tampered!!!")
    with pytest.raises(ReleaseError, match="SHA-256 mismatch"):
        verify_manifest(dist)


def test_pypi_state_classifies_absent_matches_and_conflict(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "metabrowser-0.19.0-py3-none-any.whl").write_bytes(b"whl")
    (dist / "metabrowser-0.19.0.tar.gz").write_bytes(b"tgz")
    manifest = write_manifest(
        dist_dir=dist,
        commit_sha="b" * 40,
        tag="v0.19.0",
        version="0.19.0",
        mode="release",
    )
    raw_artifacts = manifest["artifacts"]
    assert isinstance(raw_artifacts, list)
    artifacts = cast("list[dict[str, object]]", raw_artifacts)

    state_absent, _ = classify_pypi_state(manifest, fetch_release=lambda _p, _v: None)
    assert state_absent == "absent"

    matching_remote: dict[str, object] = {
        "urls": [
            {"filename": item["filename"], "digests": {"sha256": item["sha256"]}}
            for item in artifacts
        ]
    }
    state_match, _ = classify_pypi_state(manifest, fetch_release=lambda _p, _v: matching_remote)
    assert state_match == "matches"

    conflict_remote: dict[str, object] = {
        "urls": [
            {"filename": item["filename"], "digests": {"sha256": "0" * 64}} for item in artifacts
        ]
    }
    state_conflict, _ = classify_pypi_state(manifest, fetch_release=lambda _p, _v: conflict_remote)
    assert state_conflict == "conflict"


def _extract_workflow_cli_invocations(workflow_path: Path) -> list[list[str]]:
    """Extract argv lists passed to ``metab`` / ``metabrowser@...`` in release smoke steps."""

    data = cast("dict[str, Any]", yaml.safe_load(workflow_path.read_text(encoding="utf-8")))
    invocations: list[list[str]] = []
    # Match both actual `uv ... tool run ... metab <args>` / `"metabrowser@$RELEASE_VERSION" <args>`
    # shell invocations (joined across `\` continuations) and `--probe "..."` arguments.
    probe_re = re.compile(r'--probe\s+"([^"]+)"')
    cli_token_re = re.compile(r"^(?:metab|metabrowser@.*)$")
    for job in cast("dict[str, dict[str, Any]]", data.get("jobs", {})).values():
        for step in cast("list[dict[str, Any]]", job.get("steps", [])):
            run_script = step.get("run")
            if not isinstance(run_script, str):
                continue
            joined = re.sub(r"\\\n\s*", " ", run_script)
            candidates: list[str] = []
            for probe in probe_re.findall(joined):
                candidates.append(probe)
            for line in joined.splitlines():
                stripped = line.strip()
                if stripped.startswith("#") or "tool run" not in stripped:
                    continue
                for segment in stripped.split("&&"):
                    candidates.append(segment.strip().removesuffix("; then"))
            for cmd in candidates:
                tokens = shlex.split(cmd)
                for idx, token in enumerate(tokens):
                    if cli_token_re.match(token) and idx > 0 and "tool" in tokens[:idx]:
                        argv = tokens[idx + 1 :]
                        if argv:
                            invocations.append(argv)
                        break
    return invocations


def test_release_workflow_smoke_probes_parse_against_current_cli() -> None:
    """Every CLI probe in ``publish.yml`` and ``release-rehearsal.yml`` must parse against
    the current Click CLI so a CLI redesign cannot silently break post-publish verification.
    """

    repo_root = Path(__file__).resolve().parents[1]
    cli: Any = create_cli()
    runner = CliRunner()
    for relative in (
        ".github/workflows/publish.yml",
        ".github/workflows/release-rehearsal.yml",
    ):
        invocations = _extract_workflow_cli_invocations(repo_root / relative)
        assert len(invocations) >= 4, f"expected smoke + evidence probes in {relative}"
        for argv in invocations:
            probe_argv = argv if "--help" in argv else [*argv, "--help"]
            result = runner.invoke(cli, probe_argv)
            assert result.exit_code == 0, f"{relative} probe {argv!r} failed: {result.output}"

    # Confirm the parser check catches removed pre-redesign root flags such as `--doctor`.
    bad = runner.invoke(cli, ["--doctor", "--help"])
    assert bad.exit_code != 0 and "--doctor" in bad.output
