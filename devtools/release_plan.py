"""Immutable release identity, artifact manifest, PyPI idempotency, and evidence tooling.

Used by ``.github/workflows/publish.yml``, ``.github/workflows/_release-gate.yml``, and
``.github/workflows/release-rehearsal.yml``. Pure Python standard library so release
control steps run fast and without installing third-party packages.

Subcommands:
- ``validate-tag``: validate a ``vX.Y.Z`` release tag against package version, commit
  ancestry on ``origin/main``, empty ``changelog.d/``, empty ``[tool.uv.sources]``, and
  clean documentation version pins.
- ``validate-rehearsal``: validate an explicit 40-hex ``commit_sha`` for credential-free
  release rehearsal.
- ``write-manifest``: hash built wheel and sdist in ``dist/`` and write
  ``dist/artifact-manifest.json`` and ``dist/SHA256SUMS``.
- ``verify-manifest``: verify ``dist/`` matches ``dist/artifact-manifest.json`` with
  exact SHA-256 digests, byte sizes, and no extra distribution files.
- ``pypi-state``: classify PyPI release state as ``absent``, ``matches`` (idempotent
  retry with identical digests), or ``conflict`` (fail closed).
- ``write-evidence``: emit a separate ``release-evidence.json`` record without mutating
  the built artifacts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal, cast

ROOT: Final = Path(__file__).resolve().parents[1]
SEMVER_TAG: Final = re.compile(r"^v([0-9]+\.[0-9]+\.[0-9]+)$")
HEX_SHA: Final = re.compile(r"^[0-9a-f]{40}$")
VERSION_PIN_RE: Final = re.compile(r"metabrowser[@=]=?([0-9]+\.[0-9]+\.[0-9]+)")
DOC_PIN_FILES: Final[tuple[str, ...]] = (
    "skills/metabrowser/SKILL.md",
    "README.md",
    "docs/guide-installation.md",
)
MANIFEST_NAME: Final = "artifact-manifest.json"
SUMS_NAME: Final = "SHA256SUMS"
MANIFEST_SCHEMA_VERSION: Final = 1
EVIDENCE_SCHEMA_VERSION: Final = 1
GIT_TIMEOUT_S: Final = 30
HTTP_TIMEOUT_S: Final = 30
PYPI_URL_TEMPLATE: Final = "https://pypi.org/pypi/{package}/{version}/json"

PyPIState = Literal["absent", "matches", "conflict"]
Json = dict[str, object]


class ReleaseError(Exception):
    """Raised when a release gate invariant fails closed."""


def _run(args: Sequence[str], *, cwd: Path = ROOT, timeout: int = GIT_TIMEOUT_S) -> str:
    completed = subprocess.run(
        list(args),
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise ReleaseError(f"command failed ({' '.join(args)}): {detail}")
    return completed.stdout.strip()


def _file_at(root: Path, revision: str, path: str) -> str:
    return _run(["git", "show", f"{revision}:{path}"], cwd=root)


def _check_uv_sources(root: Path, revision: str) -> None:
    data = tomllib.loads(_file_at(root, revision, "pyproject.toml"))
    tool = cast("Json", data.get("tool") or {})
    uv = cast("Json", tool.get("uv") or {})
    sources = cast("Json", uv.get("sources") or {})
    if sources:
        raise ReleaseError(f"refusing to release with [tool.uv.sources] set: {sorted(sources)}")


def _check_changelog_queue_empty(root: Path) -> None:
    queue = root / "changelog.d"
    if not queue.is_dir():
        return
    leftover = sorted(entry.name for entry in queue.iterdir() if entry.name != "README.md")
    if leftover:
        raise ReleaseError(
            f"changelog.d/ still contains unreleased fragments: {', '.join(leftover)}"
        )


def _check_doc_version_pins(root: Path, revision: str, expected_version: str | None) -> None:
    errors: list[str] = []
    for rel in DOC_PIN_FILES:
        for lineno, line in enumerate(_file_at(root, revision, rel).splitlines(), start=1):
            for match in VERSION_PIN_RE.finditer(line):
                pinned = match.group(1)
                if expected_version is None or pinned != expected_version:
                    errors.append(f"{rel}:{lineno} pins metabrowser {pinned}")
    if errors:
        raise ReleaseError("stale documented version pins:\n- " + "\n- ".join(errors))


def _check_main_ancestor(root: Path, commit_sha: str, main_ref: str) -> None:
    check = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", main_ref],
        capture_output=True,
        text=True,
        check=False,
        timeout=GIT_TIMEOUT_S,
    )
    if check.returncode != 0:
        _run(
            [
                "git",
                "-C",
                str(root),
                "fetch",
                "--no-tags",
                "origin",
                "main:refs/remotes/origin/main",
            ]
        )
    ancestor = subprocess.run(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", commit_sha, main_ref],
        capture_output=True,
        text=True,
        check=False,
        timeout=GIT_TIMEOUT_S,
    )
    if ancestor.returncode != 0:
        raise ReleaseError(f"commit {commit_sha} is not an ancestor of {main_ref}")


def _package_version(root: Path) -> str:
    return _run(
        [
            "uv",
            "--config-file",
            str(root / "uv.toml"),
            "run",
            "--frozen",
            "python",
            "-c",
            "import metabrowser; print(metabrowser.__version__)",
        ],
        cwd=root,
        timeout=120,
    )


def check_checkout(root: Path, commit_sha: str, tag: str = "") -> str:
    """Cross-check the fresh checkout against the approved commit and any fetched tag."""
    checkout = _run(["git", "rev-parse", "--verify", "HEAD"], cwd=root)
    if not HEX_SHA.fullmatch(commit_sha) or checkout != commit_sha:
        raise ReleaseError(f"checkout {checkout} differs from approved commit {commit_sha}")
    if tag:
        target = _run(["git", "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}"], cwd=root)
        if target != checkout:
            raise ReleaseError(f"{tag} resolves to {target}, expected {checkout}")
    return checkout


def validate_tag(
    *,
    commit_sha: str,
    tag: str,
    root: Path = ROOT,
    main_ref: str = "origin/main",
    skip_main_ancestor_check: bool = False,
    actual_version: str | None = None,
) -> dict[str, str]:
    """Validate an immutable Python release tag and return normalized outputs."""
    match = SEMVER_TAG.fullmatch(tag)
    if match is None:
        raise ReleaseError(f"refusing non-semver release tag: {tag!r} (expected vX.Y.Z)")
    expected_version = match.group(1)
    check_checkout(root, commit_sha, tag)

    if not skip_main_ancestor_check:
        _check_main_ancestor(root, commit_sha, main_ref)
    _check_uv_sources(root, commit_sha)
    _check_changelog_queue_empty(root)
    _check_doc_version_pins(root, commit_sha, expected_version)

    resolved_version = _package_version(root) if actual_version is None else actual_version
    if resolved_version != expected_version:
        raise ReleaseError(
            f"release version mismatch: tag {tag} expects {expected_version}, "
            f"package reports {resolved_version}"
        )
    return {"tag": tag, "version": expected_version, "commit_sha": commit_sha}


def validate_rehearsal(
    *,
    commit_sha: str,
    root: Path = ROOT,
    main_ref: str = "origin/main",
    skip_main_ancestor_check: bool = False,
) -> dict[str, str]:
    """Validate an explicit immutable commit SHA for credential-free release rehearsal."""
    if not HEX_SHA.fullmatch(commit_sha):
        raise ReleaseError(
            f"commit_sha must be a full 40-character hex commit SHA, got {commit_sha!r}"
        )
    resolved = _run(["git", "-C", str(root), "rev-parse", "--verify", f"{commit_sha}^{{commit}}"])
    if resolved != commit_sha:
        raise ReleaseError(f"commit_sha {commit_sha} resolved to {resolved}")
    if not skip_main_ancestor_check:
        _check_main_ancestor(root, commit_sha, main_ref)
    _check_uv_sources(root, commit_sha)
    _check_doc_version_pins(root, commit_sha, None)
    return {"commit_sha": commit_sha}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_manifest(
    *,
    dist_dir: Path,
    commit_sha: str,
    tag: str,
    version: str,
    mode: str,
) -> Json:
    """Record built wheel and sdist digests in ``artifact-manifest.json`` and ``SHA256SUMS``."""
    if not dist_dir.is_dir():
        raise ReleaseError(f"dist directory not found: {dist_dir}")
    wheels = sorted(dist_dir.glob("*.whl"))
    sdists = sorted(dist_dir.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise ReleaseError(
            f"expected exactly 1 wheel and 1 sdist in {dist_dir}, "
            f"found {len(wheels)} wheel(s) and {len(sdists)} sdist(s)"
        )
    artifacts: list[Json] = []
    sum_lines: list[str] = []
    for artifact in [*wheels, *sdists]:
        digest = sha256_file(artifact)
        size_bytes = artifact.stat().st_size
        kind = "wheel" if artifact.name.endswith(".whl") else "sdist"
        artifacts.append(
            {
                "filename": artifact.name,
                "kind": kind,
                "sha256": digest,
                "size_bytes": size_bytes,
            }
        )
        sum_lines.append(f"{digest}  {artifact.name}")

    manifest: Json = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "mode": mode,
        "commit_sha": commit_sha,
        "tag": tag,
        "version": version,
        "built_at_utc": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "artifacts": artifacts,
    }
    (dist_dir / MANIFEST_NAME).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (dist_dir / SUMS_NAME).write_text("\n".join(sum_lines) + "\n", encoding="utf-8")
    return manifest


def verify_manifest(dist_dir: Path) -> Json:
    """Verify ``dist_dir`` matches ``artifact-manifest.json`` with no tampering or extra files."""
    manifest_path = dist_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        raise ReleaseError(f"missing {MANIFEST_NAME} in {dist_dir}")
    parsed: object = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ReleaseError(f"{MANIFEST_NAME} must contain a JSON object")
    manifest = cast("Json", parsed)
    raw_artifacts = manifest.get("artifacts")
    if not isinstance(raw_artifacts, list) or not raw_artifacts:
        raise ReleaseError(f"{MANIFEST_NAME} lists no artifacts")

    expected_names: set[str] = set()
    for raw_item in cast("list[object]", raw_artifacts):
        if not isinstance(raw_item, dict):
            raise ReleaseError(f"invalid artifact entry in {MANIFEST_NAME}")
        item = cast("Json", raw_item)
        filename = str(item.get("filename") or "")
        expected_sha = str(item.get("sha256") or "")
        expected_size = item.get("size_bytes")
        if not filename or "/" in filename or "\\" in filename:
            raise ReleaseError(f"unsafe artifact filename in {MANIFEST_NAME}: {filename!r}")
        expected_names.add(filename)
        artifact_path = dist_dir / filename
        if not artifact_path.is_file():
            raise ReleaseError(f"artifact missing from {dist_dir}: {filename}")
        actual_sha = sha256_file(artifact_path)
        if actual_sha != expected_sha:
            raise ReleaseError(
                f"SHA-256 mismatch for {filename}: expected {expected_sha}, got {actual_sha}"
            )
        actual_size = artifact_path.stat().st_size
        if actual_size != expected_size:
            raise ReleaseError(
                f"size mismatch for {filename}: expected {expected_size}, got {actual_size}"
            )

    present_dists = {
        path.name
        for path in dist_dir.iterdir()
        if path.is_file() and (path.name.endswith(".whl") or path.name.endswith(".tar.gz"))
    }
    extra = sorted(present_dists - expected_names)
    if extra:
        raise ReleaseError(f"unexpected distribution file(s) not in {MANIFEST_NAME}: {extra}")
    return manifest


def _fetch_pypi_json(package: str, version: str) -> Json | None:
    url = PYPI_URL_TEMPLATE.format(package=package, version=version)
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "metabrowser-release-plan/1"}
    )
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S) as response:
            raw: object = json.loads(response.read().decode("utf-8"))
            if not isinstance(raw, dict):
                raise ReleaseError(f"PyPI returned non-object JSON for {url}")
            return cast("Json", raw)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise ReleaseError(f"PyPI query failed ({url}): HTTP {exc.code}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ReleaseError(f"PyPI query failed ({url}): {exc}") from exc


def classify_pypi_state(
    manifest: Json,
    *,
    package: str = "metabrowser",
    fetch_release: Callable[[str, str], Json | None] = _fetch_pypi_json,
) -> tuple[PyPIState, str]:
    """Compare *manifest* against PyPI for idempotent publish retries."""
    version = str(manifest.get("version") or "")
    if not version:
        raise ReleaseError("artifact manifest is missing 'version'")
    remote = fetch_release(package, version)
    if remote is None:
        return "absent", f"{package}=={version} is not yet published on PyPI"

    raw_urls = remote.get("urls")
    if not isinstance(raw_urls, list):
        raise ReleaseError("PyPI JSON missing 'urls' list")
    remote_digests: dict[str, str] = {}
    for raw_entry in cast("list[object]", raw_urls):
        if isinstance(raw_entry, dict):
            entry = cast("Json", raw_entry)
            fname = str(entry.get("filename") or "")
            digests = entry.get("digests")
            if fname and isinstance(digests, dict):
                sha = str(cast("Json", digests).get("sha256") or "")
                if sha:
                    remote_digests[fname] = sha

    local_digests: dict[str, str] = {}
    for raw_item in cast("list[object]", manifest.get("artifacts") or []):
        if isinstance(raw_item, dict):
            item = cast("Json", raw_item)
            local_digests[str(item["filename"])] = str(item["sha256"])

    if local_digests == remote_digests:
        return (
            "matches",
            f"{package}=={version} is already on PyPI with identical SHA-256 digests",
        )
    return (
        "conflict",
        f"{package}=={version} is already on PyPI with DIFFERENT digests: "
        f"local={sorted(local_digests.items())}, remote={sorted(remote_digests.items())}",
    )


def write_evidence(
    *,
    manifest_path: Path,
    output_path: Path,
    mode: str,
    pypi_state: str,
    probes: Sequence[str],
) -> Json:
    """Write a separate release-evidence JSON file referencing the verified manifest."""
    manifest = verify_manifest(manifest_path.parent)
    evidence: Json = {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "mode": mode,
        "commit_sha": manifest.get("commit_sha", ""),
        "tag": manifest.get("tag", ""),
        "version": manifest.get("version", ""),
        "manifest_sha256": sha256_file(manifest_path),
        "pypi_state": pypi_state,
        "artifacts": manifest.get("artifacts", []),
        "smoke_probes": list(probes),
        "verified_at_utc": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return evidence


def _write_github_output(values: Mapping[str, str]) -> None:
    out_file = os.environ.get("GITHUB_OUTPUT")
    if not out_file:
        return
    with Path(out_file).open("a", encoding="utf-8") as handle:
        for key, value in values.items():
            handle.write(f"{key}={value}\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Metabrowser release verification and manifest tool."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_tag = sub.add_parser("validate-tag")
    p_tag.add_argument("--tag", required=True)
    p_tag.add_argument("--commit-sha", required=True)
    p_tag.add_argument("--root", type=Path, default=ROOT)
    p_tag.add_argument("--main-ref", default="origin/main")
    p_tag.add_argument("--skip-main-ancestor-check", action="store_true")

    p_reh = sub.add_parser("validate-rehearsal")
    p_reh.add_argument("--commit-sha", required=True)
    p_reh.add_argument("--root", type=Path, default=ROOT)
    p_reh.add_argument("--main-ref", default="origin/main")
    p_reh.add_argument("--skip-main-ancestor-check", action="store_true")

    p_write = sub.add_parser("write-manifest")
    p_write.add_argument("--dist", type=Path, default=Path("dist"))
    p_write.add_argument("--commit-sha", required=True)
    p_write.add_argument("--tag", default="")
    p_write.add_argument("--version", required=True)
    p_write.add_argument("--mode", choices=("release", "rehearsal"), required=True)

    p_verify = sub.add_parser("verify-manifest")
    p_verify.add_argument("--dist", type=Path, default=Path("dist"))

    p_pypi = sub.add_parser("pypi-state")
    p_pypi.add_argument("--manifest", type=Path, default=Path("dist") / MANIFEST_NAME)
    p_pypi.add_argument("--package", default="metabrowser")

    p_ev = sub.add_parser("write-evidence")
    p_ev.add_argument("--manifest", type=Path, default=Path("dist") / MANIFEST_NAME)
    p_ev.add_argument("--output", type=Path, default=Path("release-evidence.json"))
    p_ev.add_argument("--mode", choices=("release", "rehearsal"), required=True)
    p_ev.add_argument("--pypi-state", required=True)
    p_ev.add_argument("--probe", action="append", default=[])

    args = parser.parse_args(argv)
    try:
        if args.command == "validate-tag":
            outputs = validate_tag(
                commit_sha=args.commit_sha,
                tag=args.tag,
                root=args.root,
                main_ref=args.main_ref,
                skip_main_ancestor_check=args.skip_main_ancestor_check,
            )
            _write_github_output(outputs)
            print(json.dumps(outputs, indent=2, sort_keys=True))
            return 0
        if args.command == "validate-rehearsal":
            outputs = validate_rehearsal(
                commit_sha=args.commit_sha,
                root=args.root,
                main_ref=args.main_ref,
                skip_main_ancestor_check=args.skip_main_ancestor_check,
            )
            _write_github_output(outputs)
            print(json.dumps(outputs, indent=2, sort_keys=True))
            return 0
        if args.command == "write-manifest":
            manifest = write_manifest(
                dist_dir=args.dist,
                commit_sha=args.commit_sha,
                tag=args.tag,
                version=args.version,
                mode=args.mode,
            )
            print(json.dumps(manifest, indent=2, sort_keys=True))
            return 0
        if args.command == "verify-manifest":
            manifest = verify_manifest(args.dist)
            print(
                f"release-plan: verified {len(cast('list[object]', manifest['artifacts']))} "
                f"artifact(s) in {args.dist}"
            )
            return 0
        if args.command == "pypi-state":
            manifest = verify_manifest(args.manifest.parent)
            state, note = classify_pypi_state(manifest, package=args.package)
            _write_github_output({"state": state})
            print(f"pypi-state: {state} ({note})")
            if state == "conflict":
                return 1
            return 0
        if args.command == "write-evidence":
            evidence = write_evidence(
                manifest_path=args.manifest,
                output_path=args.output,
                mode=args.mode,
                pypi_state=args.pypi_state,
                probes=args.probe,
            )
            print(json.dumps(evidence, indent=2, sort_keys=True))
            return 0
    except ReleaseError as exc:
        print(f"::error::release-plan: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
