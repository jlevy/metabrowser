"""Tests for ``devtools/release_plan.py``."""

from __future__ import annotations

import io
import json
import os
import re
import shlex
import subprocess
import tarfile
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from click.testing import CliRunner

from devtools.release_plan import (
    DEFAULT_MAIN_REF,
    MANIFEST_NAME,
    Build,
    ReleaseError,
    classify_pypi_state,
    sha256_file,
    validate_rehearsal,
    validate_tag,
    verify_manifest,
    wait_for_pypi_state,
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


def _init_release_repo(tmp_path: Path, *, version: str = "0.19.0") -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / "pyproject.toml").write_text('[project]\nname = "metabrowser"\n', encoding="utf-8")
    (repo / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## {version}\n\n### Features\n\n- Added a feature.\n",
        encoding="utf-8",
    )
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


def test_validate_tag_rejects_bad_tag_mismatch_sources_changelog_and_stale_pins(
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

    def commit_candidate() -> str:
        _git(repo, "commit", "-qam", "candidate")
        _git(repo, "tag", "-f", "v0.19.0")
        return _git(repo, "rev-parse", "HEAD")

    # Missing, empty, comment-only, subheading-only, or fenced-only CHANGELOG.md sections fail closed.
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## 0.18.0\n\n- Old.\n", encoding="utf-8")
    sha = commit_candidate()
    with pytest.raises(ReleaseError, match="has no `## 0.19.0` section"):
        validate_tag(
            commit_sha=sha, tag="v0.19.0", root=repo, main_ref="main", actual_version="0.19.0"
        )
    for bad_changelog in (
        "# Changelog\n\n## 0.19.0\n\n## 0.18.0\n\n- Old.\n",
        "# Changelog\n\n## 0.19.0\n\n<!-- This document follows common-doc-guidelines.md. -->\n",
        "# Changelog\n\n## 0.19.0\n\n### Features\n\n### Fixes\n\n## 0.18.0\n\n- Old.\n",
    ):
        (repo / "CHANGELOG.md").write_text(bad_changelog, encoding="utf-8")
        sha = commit_candidate()
        with pytest.raises(ReleaseError, match="has no release-note entries"):
            validate_tag(
                commit_sha=sha, tag="v0.19.0", root=repo, main_ref="main", actual_version="0.19.0"
            )
    (repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n```markdown\n## 0.19.0\n\n- Fenced only.\n```\n\n## 0.18.0\n\n- Old.\n",
        encoding="utf-8",
    )
    sha = commit_candidate()
    with pytest.raises(ReleaseError, match="has no `## 0.19.0` section"):
        validate_tag(
            commit_sha=sha, tag="v0.19.0", root=repo, main_ref="main", actual_version="0.19.0"
        )
    (repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## 0.19.0\n\n- Added a feature.\n", encoding="utf-8"
    )
    sha = commit_candidate()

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


def test_validate_tag_rejects_patch_release_when_app_contract_surface_changed(
    tmp_path: Path,
) -> None:
    repo, _ = _init_release_repo(tmp_path, version="0.18.0")
    real_root = Path(__file__).resolve().parents[1]
    declaration = (real_root / "apps/macos/metab-contract.toml").read_text(encoding="utf-8")
    (repo / "apps/macos").mkdir(parents=True)
    (repo / "tests/golden").mkdir(parents=True)
    (repo / "apps/macos/metab-contract.toml").write_text(declaration, encoding="utf-8")
    (repo / "tests/golden/app-contract.txt").write_text("# golden\n", encoding="utf-8")
    (repo / "tests/golden/app-contract-copies.txt").write_text(
        "metabrowser.server_utils:DEFAULT_PORT_SEARCH_COUNT = 32\n", encoding="utf-8"
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "v0.18.0")
    _git(repo, "tag", "v0.18.0")

    # Mutate a copied constant and try to tag patch v0.18.1 -> fails closed.
    (repo / "tests/golden/app-contract-copies.txt").write_text(
        "metabrowser.server_utils:DEFAULT_PORT_SEARCH_COUNT = 16\n", encoding="utf-8"
    )
    (repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## 0.18.1\n\n- Changed port count.\n\n## 0.19.0\n\n- Changed port count.\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "contract change")
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "tag", "-f", "v0.18.1")

    with pytest.raises(ReleaseError, match="App contract changed since v0.18.0"):
        validate_tag(
            commit_sha=sha, tag="v0.18.1", root=repo, main_ref="main", actual_version="0.18.1"
        )

    # Same tree tagged as minor v0.19.0 passes.
    _git(repo, "tag", "-f", "v0.19.0")
    out = validate_tag(
        commit_sha=sha, tag="v0.19.0", root=repo, main_ref="main", actual_version="0.19.0"
    )
    assert out["version"] == "0.19.0"


def test_validate_tag_patch_warns_stdout_on_golden_only_and_fails_without_prior_tag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Tagless checkout fails closed on patch releases above 0.0.Z.
    tagless, tagless_sha = _init_release_repo(tmp_path / "tagless", version="0.18.1")
    _git(tagless, "tag", "-d", "v0.19.0")
    _git(tagless, "tag", "v0.18.1")
    with pytest.raises(ReleaseError, match="no prior v\\* release tag"):
        validate_tag(
            commit_sha=tagless_sha,
            tag="v0.18.1",
            root=tagless,
            main_ref="main",
            actual_version="0.18.1",
        )

    # Golden-only delta on a patch release passes validate-tag and emits ::warning:: on stdout.
    repo, _ = _init_release_repo(tmp_path / "golden_only", version="0.18.0")
    _git(repo, "tag", "-d", "v0.19.0")
    real_root = Path(__file__).resolve().parents[1]
    declaration = (real_root / "apps/macos/metab-contract.toml").read_text(encoding="utf-8")
    (repo / "apps/macos").mkdir(parents=True)
    (repo / "tests/golden").mkdir(parents=True)
    (repo / "apps/macos/metab-contract.toml").write_text(declaration, encoding="utf-8")
    (repo / "tests/golden/app-contract.txt").write_text("# golden\n", encoding="utf-8")
    (repo / "tests/golden/app-contract-copies.txt").write_text(
        "metabrowser.server_utils:DEFAULT_PORT_SEARCH_COUNT = 32\n", encoding="utf-8"
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "v0.18.0")
    _git(repo, "tag", "v0.18.0")

    (repo / "tests/golden/app-contract.txt").write_text("# golden bug fix\n", encoding="utf-8")
    (repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## 0.18.1\n\n- Fixed contract bug.\n", encoding="utf-8"
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "golden-only patch fix")
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "tag", "v0.18.1")

    out = validate_tag(
        commit_sha=sha, tag="v0.18.1", root=repo, main_ref="main", actual_version="0.18.1"
    )
    assert out["version"] == "0.18.1"
    captured = capsys.readouterr()
    assert "::warning::app-contract.txt changed since v0.18.0" in captured.out
    assert "::warning::" not in captured.err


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


def _distributions(
    directory: Path, *, wheel_version: str = "0.19.0", sdist_version: str = "0.19.0"
) -> Build:
    repo, sha = _init_release_repo(directory)
    dist = directory / "dist"
    dist.mkdir()
    with zipfile.ZipFile(dist / "metabrowser-0.19.0-py3-none-any.whl", "w") as wheel:
        wheel.writestr(
            "metabrowser-0.19.0.dist-info/METADATA",
            f"Name: metabrowser\nVersion: {wheel_version}\n",
        )
    with tarfile.open(dist / "metabrowser-0.19.0.tar.gz", "w:gz") as sdist:
        metadata = f"Name: metabrowser\nVersion: {sdist_version}\n".encode()
        member = tarfile.TarInfo("metabrowser-0.19.0/PKG-INFO")
        member.size = len(metadata)
        sdist.addfile(member, io.BytesIO(metadata))
    return Build(repo, sha, "v0.19.0", "0.19.0", "release", 101, 2)


def test_manifest_write_verify_tamper_and_evidence(tmp_path: Path) -> None:
    build = _distributions(tmp_path)
    dist = tmp_path / "dist"
    wheel = next(dist.glob("*.whl"))
    manifest = write_manifest(dist, build)
    digest = sha256_file(dist / MANIFEST_NAME)
    assert len(cast("list[object]", manifest["artifacts"])) == 2
    verified = verify_manifest(dist, build, digest)
    assert verified["version"] == "0.19.0"

    evidence_path = tmp_path / "evidence" / "release-evidence.json"
    evidence = write_evidence(
        dist_dir=dist,
        build=build,
        manifest_sha256=digest,
        output_path=evidence_path,
        run_attempt=3,
        initial_pypi_state="absent",
        pypi_state="matches",
        probes=["metab --help"],
    )
    assert evidence["initial_pypi_state"] == "absent" and evidence["pypi_state"] == "matches"
    assert evidence["run_attempt"] == 3 and evidence["build_attempt"] == 2
    assert evidence["checkout_sha"] == evidence["commit_sha"] == build.commit_sha
    assert json.loads(evidence_path.read_text())["manifest_sha256"] == digest
    assert sha256_file(dist / MANIFEST_NAME) == digest

    extra = dist / "metabrowser-0.19.0-extra.whl"
    extra.write_bytes(b"extra")
    with pytest.raises(ReleaseError, match="unexpected distribution"):
        verify_manifest(dist, build, digest)
    extra.unlink()
    wheel.write_bytes(b"tampered!!!")
    with pytest.raises(ReleaseError, match="SHA-256 mismatch"):
        verify_manifest(dist, build, digest)


def test_release_evidence_requires_verified_digests_even_on_retry(tmp_path: Path) -> None:
    build = _distributions(tmp_path)
    dist = tmp_path / "dist"
    write_manifest(dist, build)
    output = tmp_path / "release-evidence.json"

    def record(state: str) -> None:
        write_evidence(
            dist_dir=dist,
            build=build,
            manifest_sha256=sha256_file(dist / MANIFEST_NAME),
            output_path=output,
            run_attempt=3,
            initial_pypi_state="matches",
            pypi_state=state,
            probes=["metab --help"],
        )

    for state in ("absent", "conflict", ""):
        with pytest.raises(ReleaseError, match="digest match"):
            record(state)
        assert not output.exists()
    record("matches")
    evidence = json.loads(output.read_text())
    assert evidence["initial_pypi_state"] == evidence["pypi_state"] == "matches"


@pytest.mark.parametrize("kind", ["wheel", "sdist"])
def test_reject_substituted_package_metadata(tmp_path: Path, kind: str) -> None:
    build = _distributions(tmp_path, **{f"{kind}_version": "0.18.9"})
    with pytest.raises(ReleaseError, match="metadata"):
        write_manifest(tmp_path / "dist", build)


def test_reject_unrelated_manifest_even_with_valid_files(tmp_path: Path) -> None:
    build = _distributions(tmp_path)
    dist = tmp_path / "dist"
    write_manifest(dist, build)
    digest = sha256_file(dist / MANIFEST_NAME)
    for other in (
        replace(build, run_id=100),
        replace(build, build_attempt=1),
        replace(build, mode="rehearsal", tag=""),
        replace(build, tag="v0.18.0"),
        replace(build, version="0.18.0"),
        replace(build, commit_sha="c" * 40),
    ):
        with pytest.raises(ReleaseError):
            verify_manifest(dist, other, digest)
    with pytest.raises(ReleaseError, match="manifest SHA-256"):
        verify_manifest(dist, build, "0" * 64)

    # Even a consistent replacement manifest must describe both required distributions.
    manifest = dist / MANIFEST_NAME
    forged = json.loads(manifest.read_text())
    forged["artifacts"][1] = forged["artifacts"][0]
    manifest.write_text(json.dumps(forged))
    with pytest.raises(ReleaseError, match="artifacts"):
        verify_manifest(dist, build, sha256_file(manifest))


def test_pypi_state_classifies_absent_matches_and_conflict(tmp_path: Path) -> None:
    manifest = write_manifest(tmp_path / "dist", _distributions(tmp_path))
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

    # wait_for_pypi_state polls past transient absent (CDN lag) when require_match=True.
    clock = [0.0]
    slept: list[float] = []
    responses: list[dict[str, object] | None] = [None, None, matching_remote]

    def fake_sleep(seconds: float) -> None:
        slept.append(seconds)
        clock[0] += seconds

    state_polled, _ = wait_for_pypi_state(
        manifest,
        require_match=True,
        wait_seconds=60.0,
        poll_interval=15.0,
        fetch_release=lambda _p, _v: responses.pop(0),
        sleep=fake_sleep,
        monotonic=lambda: clock[0],
    )
    assert state_polled == "matches"
    assert slept == [15.0, 15.0]

    # Conflict fails closed immediately without waiting.
    slept.clear()
    clock[0] = 0.0
    state_fast_conflict, _ = wait_for_pypi_state(
        manifest,
        require_match=True,
        wait_seconds=60.0,
        poll_interval=15.0,
        fetch_release=lambda _p, _v: conflict_remote,
        sleep=fake_sleep,
        monotonic=lambda: clock[0],
    )
    assert state_fast_conflict == "conflict"
    assert slept == []

    # Timeout returns absent once deadline expires.
    slept.clear()
    clock[0] = 0.0
    state_timeout, _ = wait_for_pypi_state(
        manifest,
        require_match=True,
        wait_seconds=25.0,
        poll_interval=15.0,
        fetch_release=lambda _p, _v: None,
        sleep=fake_sleep,
        monotonic=lambda: clock[0],
    )
    assert state_timeout == "absent"
    assert slept == [15.0, 10.0]


def test_macos_draft_only_accepts_signed_assets_and_approved_tag(tmp_path: Path) -> None:
    repo, sha = _init_release_repo(tmp_path)
    tag = "macos-v0.3.0"
    _git(repo, "tag", tag)
    app = repo / "apps/macos"
    scripts = app / "scripts"
    scripts.mkdir(parents=True)
    for script in ("common.sh", "check-release-lib.sh", "ci-release-draft.sh"):
        source = Path(__file__).resolve().parents[1] / "apps/macos/scripts" / script
        (scripts / script).write_bytes(source.read_bytes())
    (app / "VERSION").write_text("0.3.0\n")
    (app / "release-notes").mkdir()
    (app / "release-notes/0.3.0.md").write_text("fixture\n")
    (app / "build").mkdir()
    image = app / "build/Metabrowser-0.3.0-arm64.dmg"
    sums = image.with_suffix(".dmg.sha256")
    image.write_bytes(b"signed fixture")
    sums.write_text(f"{sha256_file(image)}  {image.name}\n")
    env = {
        "PATH": os.environ["PATH"],
        "GITHUB_REF": f"refs/tags/{tag}",
        "RELEASE_TAG": tag,
        "GITHUB_SHA": sha,
        "MACOS_RELEASE_SIGNING_MODE": "notarized",
        "SIGNED_MODE": "notarized",
        "SIGNED_IMAGE_SHA256": sha256_file(image),
        "SIGNED_SUMS_SHA256": sha256_file(sums),
    }

    def verify(**changes: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(scripts / "ci-release-draft.sh"), "verify"],
            env={**env, **changes},
            check=False,
            text=True,
            capture_output=True,
            timeout=10,
        )

    good = verify()
    assert good.returncode == 0, good.stderr
    assert "notarized" in verify(SIGNED_MODE="unsigned-alpha").stderr
    assert "push commit" in verify(GITHUB_SHA="c" * 40).stderr
    image.write_bytes(b"another build")
    sums.write_text(f"{sha256_file(image)}  {image.name}\n")
    assert "digest" in verify().stderr
    assert "digest" in verify(SIGNED_SUMS_SHA256=sha256_file(sums)).stderr
    _git(repo, "commit", "--allow-empty", "-qm", "move")
    _git(repo, "tag", "-f", tag)
    _git(repo, "checkout", "--detach", sha)
    assert "resolves to" in verify().stderr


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


def test_pypi_evidence_records_the_actual_smoke_commands(tmp_path: Path) -> None:
    """Compare the workflow's smoke and evidence arguments offline, including the cutoff."""
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/publish.yml"
    jobs = yaml.safe_load(workflow.read_text())["jobs"]
    steps = cast("list[dict[str, Any]]", jobs["verify-pypi"]["steps"])
    smoke = next(step for step in steps if step.get("id") == "smoke")
    evidence = next(step for step in steps if "write-evidence" in step.get("run", ""))
    outputs = tmp_path / "outputs"

    def run(script: str, **env: str) -> list[str]:
        return subprocess.run(
            ["bash", "-eu", "-c", script],
            cwd=tmp_path,
            env={"PATH": os.environ["PATH"], "RELEASE_VERSION": "0.19.0", **env},
            text=True,
            capture_output=True,
            check=True,
            timeout=5,
        ).stdout.splitlines()

    commands = run(
        'date() { echo 2027-01-01T01:00:00Z; }\nuv() { echo "uv $*"; }\n' + smoke["run"],
        GITHUB_OUTPUT=str(outputs),
    )
    results = dict(line.split("=", 1) for line in outputs.read_text().splitlines())
    args = run(
        'python3() { printf "%s\\n" "$@"; }\n' + evidence["run"],
        SMOKE_BOUND=results["bound"],
        INITIAL_PYPI_STATE="absent",
        VERIFIED_PYPI_STATE="matches",
    )
    assert args[args.index("--initial-pypi-state") + 1] == "absent"
    assert args[args.index("--pypi-state") + 1] == "matches"
    assert [args[i + 1] for i, arg in enumerate(args) if arg == "--probe"] == commands
    assert commands and all("--exclude-newer-package metabrowser=2027-" in cmd for cmd in commands)


def test_release_gates_ignore_a_tag_named_after_remote_main(tmp_path: Path) -> None:
    repo, main = _init_release_repo(tmp_path)
    _git(repo, "update-ref", DEFAULT_MAIN_REF, main)
    _git(repo, "checkout", "-qb", "side")
    _git(repo, "commit", "--allow-empty", "-qm", "not on main")
    side = _git(repo, "rev-parse", "HEAD")
    _git(repo, "tag", DEFAULT_MAIN_REF.removeprefix("refs/remotes/"), side)
    _git(repo, "tag", "v0.19.1", side)
    with pytest.raises(ReleaseError, match="not an ancestor"):
        validate_tag(commit_sha=side, tag="v0.19.1", root=repo, actual_version="0.19.1")
    with pytest.raises(ReleaseError, match="not an ancestor"):
        validate_rehearsal(commit_sha=side, root=repo)
    assert validate_rehearsal(commit_sha=main, root=repo) == {"commit_sha": main}

    # Exercise the actual native dispatch guard before any candidate code runs.
    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/macos-app.yml"
    steps = yaml.safe_load(workflow.read_text())["jobs"]["app"]["steps"]
    guard = next(step["run"] for step in steps if "CANDIDATE_SHA" in step.get("env", {}))

    def dispatch(candidate: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", "-eu", "-c", guard],
            cwd=repo,
            env={
                "PATH": os.environ["PATH"],
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1",
                "GITHUB_REF": "refs/heads/main",
                "CANDIDATE_SHA": candidate,
            },
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )

    _git(repo, "checkout", "-q", "main")
    assert dispatch(side).returncode != 0
    assert _git(repo, "rev-parse", "HEAD") == main
    accepted = dispatch(main)
    assert accepted.returncode == 0, accepted.stderr
