"""Tests for ``devtools/release_check.py``."""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from devtools.rehearsal import WORKFLOWS, Product, macos_evidence, matching_evidence
from devtools.release_check import evaluate_readiness, render_report
from devtools.release_plan import (
    DEFAULT_MAIN_REF,
    EVIDENCE_SCHEMA_VERSION,
    Json,
    ReleaseError,
    sha256_file,
)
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


def _init_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "pyproject.toml").write_text('[project]\nname = "metabrowser"\n', encoding="utf-8")
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## 0.19.0\n\n- Ready.\n", encoding="utf-8")
    (repo / "apps/macos/release-notes").mkdir(parents=True)
    (repo / "apps/macos/VERSION").write_text("0.2.0\n", encoding="utf-8")
    (repo / "apps/macos/release-notes/0.2.0.md").write_text("# macOS 0.2.0\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "release candidate")
    return repo, _git(repo, "rev-parse", "HEAD")


def _archive(record: Json) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(zipfile.ZipInfo("release-evidence.json"), json.dumps(record))
    return buffer.getvalue()


def _python_record(sha: str) -> Json:
    return {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "product": "python",
        "mode": "rehearsal",
        "tag": "",
        "commit_sha": sha,
        "checkout_sha": sha,
        "version": "0.20.0.dev10+abcdef0",
        "manifest_sha256": "a" * 64,
        "run_id": 1001,
        "run_attempt": 2,
        "build_attempt": 1,
        "artifacts": [
            {
                "kind": kind,
                "filename": f"metabrowser-0.20.0.dev10+abcdef0{suffix}",
                "size_bytes": 42,
                "sha256": "a" * 64,
            }
            for kind, suffix in (("wheel", "-py3-none-any.whl"), ("sdist", ".tar.gz"))
        ],
    }


def _actions(
    product: Product, sha: str, record: Json, *, expired: bool = False, native_ci: bool = False
) -> Callable[[str], Json]:
    payload = _archive(record)
    mode = "native-ci" if native_ci else "rehearsal"
    workflow = "macos-app.yml" if native_ci else WORKFLOWS[product]

    def ask(endpoint: str) -> Json:
        if "/artifacts?" in endpoint:
            return {
                "artifacts": [
                    {"name": f"rehearsal-{product}-{'b' * 40}", "id": 33},
                    {
                        "name": f"{mode}-{product}-{sha}",
                        "id": 22,
                        "expired": expired,
                        "size_in_bytes": len(payload),
                        "digest": f"sha256:{hashlib.sha256(payload).hexdigest()}",
                        "workflow_run": {"id": 1001},
                    },
                ]
            }
        if endpoint.endswith("/runs/1001"):
            return {
                "id": 1001,
                "run_attempt": 2,
                "status": "completed",
                "conclusion": "success",
                "path": f".github/workflows/{workflow}",
                "event": "workflow_dispatch",
                "head_branch": "main",
                "head_sha": "b" * 40,
            }
        if "/jobs?" in endpoint:
            return {"jobs": [{"name": "ci-ok", "conclusion": "success"}]}
        return {
            "workflow_runs": [
                {
                    "id": 2000,
                    "run_attempt": 1,
                    "status": "completed",
                    "conclusion": "success",
                    "head_sha": sha,
                    "head_branch": "main",
                    "event": "push",
                }
            ]
        }

    return ask


@pytest.mark.parametrize("product", ["python", "macos"])
def test_rehearsal_uses_input_and_tested_checkout_instead_of_latest_dispatch(
    tmp_path: Path, product: Product
) -> None:
    repo, sha = _init_repo(tmp_path)
    if product == "macos":
        build = repo / "apps/macos/build"
        build.mkdir(parents=True)
        (build.parent / "VERSION").write_text("0.3.0\n")
        image = build / "Metabrowser-0.3.0-arm64.dmg"
        image.write_bytes(b"rehearsal")
        checksum = image.with_suffix(".dmg.sha256")
        checksum.write_text(f"{sha256_file(image)}  {image.name}\n")
        record = macos_evidence(repo, sha, 1001, 2)
        dispatch = macos_evidence(repo, sha, 1001, 2, mode="native-ci")
        ask = _actions(product, sha, dispatch, native_ci=True)

        def skipped_push(endpoint: str) -> Json:
            if "/macos-app.yml/runs?" in endpoint:
                return {"workflow_runs": []}
            return ask(endpoint)

        _, items = evaluate_readiness(
            root=repo,
            product=product,
            commit=sha,
            main_ref="main",
            ask=skipped_push,
            download=lambda _id: _archive(dispatch),
            require_rehearsal=True,
        )
        verdicts = {item.name: item.status for item in items}
        assert verdicts["CI (macos-app.yml)"] == "PASS"
        assert verdicts["Rehearsal (macos-release-rehearsal.yml)"] == "FAIL"
        image.write_bytes(b"wrong")
        with pytest.raises(ReleaseError, match="checksum"):
            macos_evidence(repo, sha, 1001, 2)
    else:
        record = _python_record(sha)
    payload = _archive(record)
    run = matching_evidence(product, sha, _actions(product, sha, record), lambda _id: payload)
    assert "run 1001 attempt 2" in run
    for key, value in {
        "checkout_sha": "c" * 40,
        "commit_sha": "b" * 40,
        "product": "other",
        "mode": "release",
        "run_id": 999,
        "run_attempt": 1,
        "artifacts": [],
    }.items():
        changed = {**record, key: value}
        with pytest.raises(ReleaseError):
            matching_evidence(
                product,
                sha,
                _actions(product, sha, changed),
                lambda _id, data=changed: _archive(data),
            )
    with pytest.raises(ReleaseError, match="digest"):
        matching_evidence(product, sha, _actions(product, sha, record), lambda _id: b"substituted")
    with pytest.raises(ReleaseError, match="expired"):
        matching_evidence(
            product, sha, _actions(product, sha, record, expired=True), lambda _id: payload
        )


def test_release_check_passes_when_ci_and_release_invariants_are_green(tmp_path: Path) -> None:
    repo, sha = _init_repo(tmp_path)
    record = _python_record(sha)
    fake_ask = _actions("python", sha, record)

    resolved, items = evaluate_readiness(
        download=lambda _id: _archive(record),
        root=repo,
        product="python",
        commit=sha,
        main_ref="main",
        require_rehearsal=True,
        ask=fake_ask,
    )
    assert resolved == sha
    assert all(item.status == "PASS" for item in items)

    def missing_verdict(endpoint: str) -> Json:
        return {"jobs": []} if "/jobs?" in endpoint else fake_ask(endpoint)

    _, bad = evaluate_readiness(
        root=repo,
        product="python",
        commit=sha,
        main_ref="main",
        ask=missing_verdict,
        download=lambda _id: _archive(record),
    )
    assert any("ci-ok" in item.detail and item.status == "FAIL" for item in bad)
    rendered = render_report("python", sha, items)
    assert "release-rehearsal.yml" in rendered
    assert "gh release create" in rendered or "--verify-tag" in rendered


def test_app_readiness_reads_pending_minimum_from_the_candidate(tmp_path: Path) -> None:
    repo, _ = _init_repo(tmp_path)
    requirement = repo / "apps/macos/Sources/ShellCore/Setup/MetabVersion.swift"
    requirement.parent.mkdir(parents=True)
    source = "public static let minimumRelease = [0, 20, 0]\npublic static let isReleased = "
    requirement.write_text(source + "false\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "pending minimum")
    requirement.write_text(source + "true\n")
    _, items = evaluate_readiness(
        root=repo,
        product="macos",
        main_ref="main",
        ask=lambda _: {"workflow_runs": [], "artifacts": []},
    )
    minimum = next(item for item in items if item.name == "App CLI minimum")
    assert minimum.status == "FAIL" and "0.20.0 marked pending" in minimum.detail


def test_release_check_flags_missing_changelog_and_failed_ci(tmp_path: Path) -> None:
    repo, _ = _init_repo(tmp_path)
    (repo / "CHANGELOG.md").unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "remove changelog")
    sha = _git(repo, "rev-parse", "HEAD")

    def fake_ask(endpoint: str) -> dict[str, object]:
        if "ci.yml" in endpoint:
            return {"workflow_runs": [{"id": 2002, "status": "completed", "conclusion": "failure"}]}
        return {"workflow_runs": []}

    _, items = evaluate_readiness(
        root=repo,
        product="python",
        commit=sha,
        main_ref="main",
        require_rehearsal=True,
        ask=fake_ask,
    )
    by_name = {item.name: item.status for item in items}
    assert by_name["Changelog"] == "FAIL"
    assert by_name["CI (ci.yml)"] == "FAIL"
    assert by_name["Rehearsal (release-rehearsal.yml)"] == "FAIL"


def test_readiness_checks_remote_main_even_with_a_matching_tag_name(tmp_path: Path) -> None:
    repo, main = _init_repo(tmp_path)
    _git(repo, "update-ref", DEFAULT_MAIN_REF, main)
    _git(repo, "commit", "--allow-empty", "-qm", "local only")
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "tag", DEFAULT_MAIN_REF.removeprefix("refs/remotes/"), sha)
    record = _python_record(sha)
    _, items = evaluate_readiness(
        root=repo,
        commit=sha,
        ask=_actions("python", sha, record),
        download=lambda _id: _archive(record),
    )
    assert [(item.name, item.status) for item in items if item.status != "PASS"] == [
        ("Main ancestry", "FAIL")
    ]


def test_release_check_macos_verifies_release_notes_file(tmp_path: Path) -> None:
    repo, _ = _init_repo(tmp_path)
    requirement = repo / "apps/macos/Sources/ShellCore/Setup/MetabVersion.swift"
    requirement.parent.mkdir(parents=True)
    requirement.write_text(
        "public static let minimumRelease = [0, 19, 0]\npublic static let isReleased = true\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "released cli minimum")
    sha = _git(repo, "rev-parse", "HEAD")

    build = repo / "apps/macos/build"
    build.mkdir(parents=True)
    image = build / "Metabrowser-0.2.0-arm64.dmg"
    image.write_bytes(b"rehearsal")
    checksum = image.with_suffix(".dmg.sha256")
    checksum.write_text(f"{sha256_file(image)}  {image.name}\n", encoding="utf-8")
    record = macos_evidence(repo, sha, 1001, 2)
    payload = _archive(record)

    _, items = evaluate_readiness(
        root=repo,
        product="macos",
        commit=sha,
        main_ref="main",
        require_rehearsal=True,
        ask=_actions("macos", sha, record),
        download=lambda _id: payload,
    )
    by_name = {item.name: item.status for item in items}
    assert by_name["Release notes"] == "PASS"
    assert by_name["App CLI minimum"] == "PASS"
    assert by_name["Rehearsal (macos-release-rehearsal.yml)"] == "PASS"

    (repo / "apps/macos/release-notes/0.2.0.md").unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "drop macos notes")
    sha2 = _git(repo, "rev-parse", "HEAD")
    record2 = macos_evidence(repo, sha2, 1001, 2)
    payload2 = _archive(record2)
    _, items2 = evaluate_readiness(
        root=repo,
        product="macos",
        commit=sha2,
        main_ref="main",
        require_rehearsal=True,
        ask=_actions("macos", sha2, record2),
        download=lambda _id: payload2,
    )
    by_name2 = {item.name: item.status for item in items2}
    assert by_name2["Release notes"] == "FAIL"


def test_release_check_python_validates_version_changelog_and_app_contract(tmp_path: Path) -> None:
    repo, _ = _init_repo(tmp_path)
    real_root = Path(__file__).resolve().parents[1]
    declaration = (real_root / "apps/macos/metab-contract.toml").read_text(encoding="utf-8")
    (repo / "apps/macos").mkdir(parents=True, exist_ok=True)
    (repo / "tests/golden").mkdir(parents=True, exist_ok=True)
    (repo / "apps/macos/metab-contract.toml").write_text(declaration, encoding="utf-8")
    (repo / "tests/golden/app-contract.txt").write_text("# golden\n", encoding="utf-8")
    (repo / "tests/golden/app-contract-copies.txt").write_text(
        "metabrowser.server_utils:DEFAULT_PORT_SEARCH_COUNT = 32\n", encoding="utf-8"
    )
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## 0.18.0\n\n- Old.\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "v0.18.0")
    _git(repo, "tag", "v0.18.0")

    # Mutate copied constant without drafting a new CHANGELOG section yet.
    (repo / "tests/golden/app-contract-copies.txt").write_text(
        "metabrowser.server_utils:DEFAULT_PORT_SEARCH_COUNT = 16\n", encoding="utf-8"
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "change contract")
    sha = _git(repo, "rev-parse", "HEAD")
    record = _python_record(sha)
    ok_ask = _actions("python", sha, record)
    ok_download = lambda _id: _archive(record)

    # Without --version and with no newer CHANGELOG heading, both Changelog and App contract WARN.
    _, items_pre = evaluate_readiness(
        root=repo,
        product="python",
        commit=sha,
        main_ref="main",
        ask=ok_ask,
        download=ok_download,
    )
    by_name_pre = {item.name: item.status for item in items_pre}
    assert by_name_pre["Changelog"] == "WARN"
    assert by_name_pre["App contract"] == "WARN"

    # Explicit patch --version fails both missing Changelog section and App contract surface change.
    _, items_patch = evaluate_readiness(
        root=repo,
        product="python",
        commit=sha,
        main_ref="main",
        version="0.18.1",
        ask=ok_ask,
        download=ok_download,
    )
    by_name_patch = {item.name: item.status for item in items_patch}
    assert by_name_patch["Changelog"] == "FAIL"
    assert by_name_patch["App contract"] == "FAIL"

    # Drafting ## 0.19.0 makes both Changelog and App contract PASS.
    (repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## 0.19.0\n\n- Updated contract.\n\n## 0.18.0\n\n- Old.\n",
        encoding="utf-8",
    )
    _git(repo, "add", "CHANGELOG.md")
    _git(repo, "commit", "-qm", "draft 0.19.0")
    sha2 = _git(repo, "rev-parse", "HEAD")
    record2 = _python_record(sha2)
    _, items_minor = evaluate_readiness(
        root=repo,
        product="python",
        commit=sha2,
        main_ref="main",
        version="0.19.0",
        ask=_actions("python", sha2, record2),
        download=lambda _id: _archive(record2),
    )
    assert all(item.status == "PASS" for item in items_minor)


def test_routine_release_check_treats_missing_rehearsal_as_non_blocking_warn(
    tmp_path: Path,
) -> None:
    repo, sha = _init_repo(tmp_path)

    def ci_only_ask(endpoint: str) -> Json:
        if "/artifacts?" in endpoint:
            return {"artifacts": []}
        if "/jobs?" in endpoint:
            return {"jobs": [{"name": "ci-ok", "conclusion": "success"}]}
        return {
            "workflow_runs": [
                {
                    "id": 2000,
                    "run_attempt": 1,
                    "status": "completed",
                    "conclusion": "success",
                    "head_sha": sha,
                    "head_branch": "main",
                    "event": "push",
                }
            ]
        }

    _, items = evaluate_readiness(
        root=repo,
        product="python",
        commit=sha,
        main_ref="main",
        ask=ci_only_ask,
    )
    assert not any(item.status == "FAIL" for item in items)
    rehearsal = next(item for item in items if item.name == "Rehearsal (release-rehearsal.yml)")
    assert rehearsal.status == "WARN"
    assert "optional for routine releases" in rehearsal.detail

    py_report = render_report("python", sha, items)
    assert "1. Tag approved commit directly:" in py_report
    assert "Optional (release-pipeline or packaging changes only):" in py_report
    assert "release-rehearsal.yml" in py_report

    mac_report = render_report("macos", sha, items)
    assert "1. Tag approved commit directly:" in mac_report
    assert "make macos-check-release" in mac_report
    assert "Optional (release-pipeline, packaging, or signing changes only):" in mac_report
    assert "macos-release-rehearsal.yml" in mac_report
