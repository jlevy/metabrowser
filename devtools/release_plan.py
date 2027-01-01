"""Immutable release identity, artifact manifest, PyPI idempotency, and evidence tooling.

Used by ``.github/workflows/publish.yml``, ``.github/workflows/_release-gate.yml``, and
``.github/workflows/release-rehearsal.yml``. Pure Python standard library so release
control steps run fast and without installing third-party packages.

Subcommands:
- ``validate-tag``: validate a ``vX.Y.Z`` release tag against package version, commit
  ancestry on ``origin/main``, a non-empty ``CHANGELOG.md`` section for ``X.Y.Z``,
  macOS app-contract version rules against the previous ``v*`` tag, empty
  ``[tool.uv.sources]``, and clean documentation version pins.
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
import tarfile
import time
import tomllib
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from email.parser import BytesHeaderParser
from pathlib import Path
from typing import Final, Literal, cast

from devtools import app_contract

ROOT: Final = Path(__file__).resolve().parents[1]
SEMVER_TAG: Final = re.compile(r"^v([0-9]+\.[0-9]+\.[0-9]+)$")
HEX_SHA: Final = re.compile(r"^[0-9a-f]{40}$")
VERSION_PIN_RE: Final = re.compile(r"metabrowser[@=]=?([0-9]+\.[0-9]+\.[0-9]+)")
_FENCE_RE: Final = re.compile(r"^\s*(`{3,}|~{3,})")
_SEMVER_H2_RE: Final = re.compile(r"^## ([0-9]+\.[0-9]+\.[0-9]+)(?:\s|$)")
_TOP_HEADING_RE: Final = re.compile(r"^#{1,2} ")
_ANY_HEADING_RE: Final = re.compile(r"^#{1,6}\s")
_HTML_COMMENT_RE: Final = re.compile(r"<!--.*?-->", re.DOTALL)
DOC_PIN_FILES: Final[tuple[str, ...]] = (
    "skills/metabrowser/SKILL.md",
    "README.md",
    "docs/guide-installation.md",
)
MANIFEST_NAME: Final = "artifact-manifest.json"
SUMS_NAME: Final = "SHA256SUMS"
MANIFEST_SCHEMA_VERSION: Final = 2
EVIDENCE_SCHEMA_VERSION: Final = 2
PACKAGE_VERSION: Final = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:\.dev[0-9]+(?:\+[a-z0-9.]+)?)?")
# A fetched tag named origin/main takes precedence over the remote-tracking branch.
DEFAULT_MAIN_REF: Final = "refs/remotes/origin/main"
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


def _iter_unfenced_lines(text: str) -> Sequence[tuple[int, str]]:
    """Return ``(index, line)`` pairs outside Markdown fenced code blocks."""
    lines = text.splitlines()
    out: list[tuple[int, str]] = []
    fence_char: str | None = None
    fence_len = 0
    for index, line in enumerate(lines):
        match = _FENCE_RE.match(line)
        if match is not None:
            marker = match.group(1)
            if fence_char is None:
                fence_char = marker[0]
                fence_len = len(marker)
                continue
            if (
                marker[0] == fence_char
                and len(marker) >= fence_len
                and not line[match.end() :].strip()
            ):
                fence_char = None
                fence_len = 0
                continue
        if fence_char is None:
            out.append((index, line))
    return out


def latest_changelog_version(text: str) -> str | None:
    """Return the topmost ``## X.Y.Z`` semantic version heading in *text*, ignoring fences."""
    for _, line in _iter_unfenced_lines(text):
        match = _SEMVER_H2_RE.match(line)
        if match is not None:
            return match.group(1)
    return None


def changelog_section_problem(text: str, expected_version: str) -> str | None:
    """Return a problem string if ``CHANGELOG.md`` lacks a real ``## X.Y.Z`` section."""
    lines = text.splitlines()
    unfenced = _iter_unfenced_lines(text)
    heading_re = re.compile(rf"^## {re.escape(expected_version)}(?:\s|$)")
    start_pos: int | None = None
    start_line = 0
    for pos, (line_index, line) in enumerate(unfenced):
        if heading_re.match(line) is not None:
            start_pos = pos
            start_line = line_index + 1
            break
    if start_pos is None:
        return f"CHANGELOG.md has no `## {expected_version}` section for release {expected_version}"

    end_line = len(lines)
    for line_index, line in unfenced[start_pos + 1 :]:
        if _TOP_HEADING_RE.match(line) is not None:
            end_line = line_index
            break

    body = "\n".join(lines[start_line:end_line])
    without_comments = _HTML_COMMENT_RE.sub("", body)
    substantive = [
        line.strip()
        for line in without_comments.splitlines()
        if line.strip() and _ANY_HEADING_RE.match(line.strip()) is None
    ]
    if not substantive:
        return f"CHANGELOG.md section `## {expected_version}` has no release-note entries"
    return None


def _check_changelog_has_version(root: Path, revision: str, expected_version: str) -> None:
    try:
        text = _file_at(root, revision, "CHANGELOG.md")
    except ReleaseError as error:
        raise ReleaseError("CHANGELOG.md is missing") from error
    problem = changelog_section_problem(text, expected_version)
    if problem is not None:
        raise ReleaseError(problem)


def _check_app_contract_version(root: Path, revision: str, expected_version: str) -> None:
    try:
        _, _, patch = app_contract.parse_semver(expected_version)
        if patch == 0:
            # Minor/major releases may change the declared surface, but still verify the
            # candidate declaration parses cleanly if present.
            app_contract.declared_surface(
                app_contract._read_at(root, revision, app_contract.DECLARATION_REL),  # pyright: ignore[reportPrivateUsage]
                app_contract._read_at(root, revision, app_contract.COPIES_REL),  # pyright: ignore[reportPrivateUsage]
                strict=True,
            )
            return
        # Surface changes on a patch release always fail closed; golden-only changes on a
        # patch release emit a GitHub Actions workflow warning here on stdout (while
        # pre-tag `check-release` and `release_check.py --version` require explicit
        # `--allow-contract-fix` confirmation).
        delta, problems = app_contract.evaluate_release(
            root,
            expected_version,
            head=revision,
            allow_contract_fix=True,
        )
    except app_contract.ContractError as error:
        raise ReleaseError(f"app-contract release check failed: {error}") from error
    if problems:
        raise ReleaseError("\n".join(problems))
    if delta is not None and delta.golden_changed:
        print(
            f"::warning::app-contract.txt changed since {delta.since_tag} while the declared "
            "surface is unchanged; proceeding as a contract-preserving patch fix.",
            file=sys.stdout,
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
                f"refs/heads/main:{DEFAULT_MAIN_REF}",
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
    main_ref: str = DEFAULT_MAIN_REF,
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
    _check_changelog_has_version(root, commit_sha, expected_version)
    _check_app_contract_version(root, commit_sha, expected_version)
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
    main_ref: str = DEFAULT_MAIN_REF,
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


@dataclass(frozen=True, slots=True)
class Build:
    """Inputs supplied independently of the files downloaded from Actions."""

    root: Path
    commit_sha: str
    tag: str
    version: str
    mode: str
    run_id: int
    build_attempt: int

    def identity(self) -> Json:
        if self.mode == "release":
            if not SEMVER_TAG.fullmatch(self.tag) or self.tag != f"v{self.version}":
                raise ReleaseError(f"release tag {self.tag} does not match version {self.version}")
        elif self.mode != "rehearsal" or self.tag:
            raise ReleaseError("only a release may specify a tag")
        if not PACKAGE_VERSION.fullmatch(self.version) or min(self.run_id, self.build_attempt) < 1:
            raise ReleaseError("invalid package version, run ID or build attempt")
        return {
            "product": "python",
            "mode": self.mode,
            "commit_sha": self.commit_sha,
            "checkout_sha": check_checkout(self.root, self.commit_sha, self.tag),
            "tag": self.tag,
            "version": self.version,
            "run_id": self.run_id,
            "build_attempt": self.build_attempt,
        }


def _check_metadata(wheel: Path, sdist: Path, version: str) -> None:
    """Inspect metadata without extracting or executing either downloaded distribution."""
    stem = f"metabrowser-{version}"
    try:
        with zipfile.ZipFile(wheel) as archive:
            names = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
            if names != [f"{stem}.dist-info/METADATA"]:
                raise ReleaseError(f"unexpected wheel metadata paths: {names}")
            wheel_info = archive.read(names[0])
        with tarfile.open(sdist, "r:gz") as bundle:
            members = [m for m in bundle if m.name.count("/") == 1 and m.name.endswith("/PKG-INFO")]
            if (
                len(members) != 1
                or not members[0].isfile()
                or members[0].name != f"{stem}/PKG-INFO"
            ):
                raise ReleaseError(f"expected one {stem}/PKG-INFO metadata file")
            stream = bundle.extractfile(members[0])
            if stream is None:
                raise ReleaseError(f"missing metadata in {sdist.name}")
            with stream:
                sdist_info = stream.read()
    except (tarfile.TarError, zipfile.BadZipFile, OSError, EOFError) as exc:
        raise ReleaseError(f"cannot inspect distribution metadata: {exc}") from exc
    for path, content in ((wheel, wheel_info), (sdist, sdist_info)):
        info = BytesHeaderParser().parsebytes(content)
        if info.get_all("Name") != ["metabrowser"] or info.get_all("Version") != [version]:
            raise ReleaseError(f"{path.name} metadata must identify metabrowser=={version}")


def artifact(path: Path, kind: str) -> Json:
    if not path.is_file() or path.is_symlink():
        raise ReleaseError(f"missing or unsafe {kind} file: {path}")
    return {
        "filename": path.name,
        "kind": kind,
        "sha256": sha256_file(path),
        "size_bytes": path.stat().st_size,
    }


def _distributions(dist: Path, version: str) -> tuple[Path, Path]:
    wheel = dist / f"metabrowser-{version}-py3-none-any.whl"
    sdist = dist / f"metabrowser-{version}.tar.gz"
    found = {*dist.glob("*.whl"), *dist.glob("*.tar.gz")}
    if found != {wheel, sdist}:
        raise ReleaseError(f"missing or unexpected distribution files for metabrowser=={version}")
    return wheel, sdist


def _checksum_file(artifacts: list[Json]) -> str:
    return "".join(f"{item['sha256']}  {item['filename']}\n" for item in artifacts)


def write_manifest(dist_dir: Path, build: Build) -> Json:
    """Freeze the two inspected distributions and their producing run."""
    identity = build.identity()
    wheel, sdist = _distributions(dist_dir, build.version)
    artifacts = [artifact(wheel, "wheel"), artifact(sdist, "sdist")]
    _check_metadata(wheel, sdist, build.version)
    manifest: Json = {
        **identity,
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "built_at_utc": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "artifacts": artifacts,
    }
    (dist_dir / MANIFEST_NAME).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (dist_dir / SUMS_NAME).write_text(_checksum_file(artifacts), encoding="utf-8")
    return manifest


def verify_manifest(dist_dir: Path, build: Build, manifest_sha256: str) -> Json:
    """Require the build job's manifest digest, expected identity and exact artifact set."""
    identity = build.identity()
    manifest_path = dist_dir / MANIFEST_NAME
    if sha256_file(manifest_path) != manifest_sha256:
        raise ReleaseError("manifest SHA-256 differs from the build job's output")
    parsed: object = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ReleaseError(f"{MANIFEST_NAME} must contain a JSON object")
    manifest = cast("Json", parsed)
    for field, expected in {**identity, "schema_version": MANIFEST_SCHEMA_VERSION}.items():
        if manifest.get(field) != expected:
            raise ReleaseError(f"{MANIFEST_NAME} disagrees with expected {field} {expected!r}")
    wheel, sdist = _distributions(dist_dir, build.version)
    artifacts = [artifact(wheel, "wheel"), artifact(sdist, "sdist")]
    if manifest.get("artifacts") != artifacts:
        raise ReleaseError("artifacts differ from manifest (name, kind, size or SHA-256 mismatch)")
    if (dist_dir / SUMS_NAME).read_text(encoding="utf-8") != _checksum_file(artifacts):
        raise ReleaseError(f"{SUMS_NAME} disagrees with the verified artifacts")
    _check_metadata(wheel, sdist, build.version)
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


def wait_for_pypi_state(
    manifest: Json,
    *,
    require_match: bool = False,
    wait_seconds: float = 0.0,
    poll_interval: float = 15.0,
    package: str = "metabrowser",
    fetch_release: Callable[[str, str], Json | None] = _fetch_pypi_json,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> tuple[PyPIState, str]:
    """Classify PyPI state, optionally polling past CDN propagation lag when *require_match*.

    PyPI's Simple API can serve a newly published wheel before ``/pypi/<pkg>/<ver>/json``
    invalidates its 404 edge cache. When *require_match* and *wait_seconds* > 0, retry
    only ``absent`` responses until the deadline; ``matches`` returns immediately and
    ``conflict`` fails closed immediately without waiting.
    """
    if wait_seconds < 0:
        raise ReleaseError(f"wait_seconds must be non-negative, got {wait_seconds}")
    if poll_interval <= 0:
        raise ReleaseError(f"poll_interval must be positive, got {poll_interval}")
    deadline = monotonic() + wait_seconds
    attempt = 1
    while True:
        state, note = classify_pypi_state(
            manifest,
            package=package,
            fetch_release=fetch_release,
        )
        if state != "absent" or not require_match:
            return state, note
        remaining = deadline - monotonic()
        if remaining <= 0:
            return state, note
        delay = min(poll_interval, remaining)
        print(
            f"pypi-state: {note} (attempt {attempt}); retrying in {delay:.0f}s for CDN propagation...",
            file=sys.stderr,
        )
        sleep(delay)
        attempt += 1


def write_evidence(
    *,
    dist_dir: Path,
    build: Build,
    manifest_sha256: str,
    output_path: Path,
    run_attempt: int,
    pypi_state: str,
    probes: Sequence[str],
    initial_pypi_state: str | None = None,
) -> Json:
    """Write a separate release-evidence JSON file referencing the verified manifest."""
    manifest = verify_manifest(dist_dir, build, manifest_sha256)
    evidence: Json = {
        **build.identity(),
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "run_attempt": run_attempt,
        "manifest_sha256": manifest_sha256,
        "pypi_state": pypi_state,
        "artifacts": manifest.get("artifacts", []),
        "smoke_probes": list(probes),
        "verified_at_utc": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if build.mode == "release":
        if initial_pypi_state not in ("absent", "matches") or pypi_state != "matches":
            raise ReleaseError("release evidence requires a successful PyPI digest match")
        evidence["initial_pypi_state"] = initial_pypi_state
    elif initial_pypi_state is not None or pypi_state != "not-applicable":
        raise ReleaseError("rehearsal evidence cannot claim PyPI publication")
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
    p_tag.add_argument("--main-ref", default=DEFAULT_MAIN_REF)
    p_tag.add_argument("--skip-main-ancestor-check", action="store_true")

    p_reh = sub.add_parser("validate-rehearsal")
    p_reh.add_argument("--commit-sha", required=True)
    p_reh.add_argument("--root", type=Path, default=ROOT)
    p_reh.add_argument("--main-ref", default=DEFAULT_MAIN_REF)
    p_reh.add_argument("--skip-main-ancestor-check", action="store_true")

    p_write = sub.add_parser("write-manifest")
    p_verify = sub.add_parser("verify-manifest")
    p_pypi = sub.add_parser("pypi-state")
    p_pypi.add_argument("--require-match", action="store_true")
    p_pypi.add_argument("--wait-seconds", type=float, default=0.0)
    p_pypi.add_argument("--poll-interval", type=float, default=15.0)
    p_ev = sub.add_parser("write-evidence")
    p_ev.add_argument("--output", type=Path, default=Path("release-evidence.json"))
    p_ev.add_argument("--initial-pypi-state", choices=("absent", "matches"))
    p_ev.add_argument("--pypi-state", required=True)
    p_ev.add_argument("--probe", action="append", default=[])
    for command in (p_write, p_verify, p_pypi, p_ev):
        command.add_argument("--dist", type=Path, default=Path("dist"))
        command.add_argument("--mode", choices=("release", "rehearsal"), required=True)
        command.add_argument("--commit-sha", default=os.environ.get("RELEASE_COMMIT", ""))
        command.add_argument("--tag", default=os.environ.get("RELEASE_TAG", ""))
        command.add_argument("--version", default=os.environ.get("RELEASE_VERSION", ""))
        command.add_argument("--run-id", type=int, default=os.environ.get("GITHUB_RUN_ID", "0"))
        command.add_argument(
            "--run-attempt", type=int, default=os.environ.get("GITHUB_RUN_ATTEMPT", "0")
        )
        if command is not p_write:
            command.add_argument("--manifest-sha256", default=os.environ.get("MANIFEST_SHA256", ""))
            command.add_argument(
                "--build-attempt", type=int, default=os.environ.get("BUILD_ATTEMPT", "0")
            )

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
        writing = args.command == "write-manifest"
        build = Build(
            ROOT,
            args.commit_sha,
            args.tag,
            args.version,
            args.mode,
            args.run_id,
            args.run_attempt if writing else args.build_attempt,
        )
        if args.run_attempt < build.build_attempt:
            raise ReleaseError("build attempt is newer than this run attempt")
        if writing:
            manifest = write_manifest(args.dist, build)
            _write_github_output(
                {
                    "manifest_sha256": sha256_file(args.dist / MANIFEST_NAME),
                    "build_attempt": str(build.build_attempt),
                    "version": build.version,
                }
            )
            print(json.dumps(manifest, indent=2, sort_keys=True))
            return 0
        if args.command == "write-evidence":
            evidence = write_evidence(
                dist_dir=args.dist,
                build=build,
                manifest_sha256=args.manifest_sha256,
                output_path=args.output,
                run_attempt=args.run_attempt,
                initial_pypi_state=args.initial_pypi_state,
                pypi_state=args.pypi_state,
                probes=args.probe,
            )
            print(json.dumps(evidence, indent=2, sort_keys=True))
            return 0
        manifest = verify_manifest(args.dist, build, args.manifest_sha256)
        if args.command == "pypi-state":
            if build.mode != "release":
                raise ReleaseError("can only verify PyPI state for a release")
            state, note = wait_for_pypi_state(
                manifest,
                require_match=args.require_match,
                wait_seconds=args.wait_seconds,
                poll_interval=args.poll_interval,
            )
            _write_github_output({"state": state})
            print(f"pypi-state: {state} ({note})")
            if state == "conflict" or (args.require_match and state != "matches"):
                return 1
        else:
            print(f"release-plan: verified distributions for {build.version} at {build.commit_sha}")
    except (ReleaseError, OSError, ValueError) as exc:
        print(f"::error::release-plan: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
