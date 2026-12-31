"""Record native rehearsal results and match either product's evidence to an Actions run."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Final, Literal, cast

from devtools.release_plan import (
    EVIDENCE_SCHEMA_VERSION,
    PACKAGE_VERSION,
    ROOT,
    Json,
    ReleaseError,
    artifact,
    check_checkout,
)

Product = Literal["python", "macos"]
Mode = Literal["rehearsal", "native-ci"]
EVIDENCE_FILE: Final = "release-evidence.json"
SHA256: Final = re.compile("[0-9a-f]{64}")
REPOSITORY: Final = "repos/{owner}/{repo}/actions"
WORKFLOWS: Final[dict[Product, str]] = {
    "python": "release-rehearsal.yml",
    "macos": "macos-release-rehearsal.yml",
}


def _filenames(product: Product, version: str) -> dict[str, str]:
    if product == "macos":
        image = f"Metabrowser-{version}-arm64.dmg"
        return {"dmg": image, "checksum": f"{image}.sha256"}
    return {
        "wheel": f"metabrowser-{version}-py3-none-any.whl",
        "sdist": f"metabrowser-{version}.tar.gz",
    }


def macos_evidence(
    root: Path, commit_sha: str, run_id: int, attempt: int, *, mode: Mode = "rehearsal"
) -> Json:
    checkout = check_checkout(root, commit_sha)
    app = root / "apps/macos"
    version = (app / "VERSION").read_text().strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ReleaseError(f"invalid app version {version!r}")
    paths = _filenames("macos", version)
    dist = app / "build"
    image = artifact(dist / paths["dmg"], "dmg")
    checksum = artifact(dist / paths["checksum"], "checksum")
    expected = f"{image['sha256']}  {image['filename']}\n"
    if (dist / paths["checksum"]).read_text() != expected:
        raise ReleaseError("checksum does not describe the rehearsed disk image")
    return {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "product": "macos",
        "mode": mode,
        "signing_mode": "ad-hoc",
        "tag": "",
        "version": version,
        "commit_sha": commit_sha,
        "checkout_sha": checkout,
        "run_id": run_id,
        "run_attempt": attempt,
        "build_attempt": attempt,
        "artifacts": [image, checksum],
    }


def _positive(value: object) -> int:
    if type(value) is not int or value < 1:
        raise ReleaseError("expected a positive integer in Actions evidence")
    return value


def _records(data: object) -> list[Json]:
    if not isinstance(data, list) or not all(
        isinstance(row, dict) for row in cast("list[object]", data)
    ):
        raise ReleaseError("malformed Actions artifact list")
    return cast("list[Json]", data)


def _read_archive(info: Json, download: Callable[[int], bytes]) -> Json:
    if info.get("expired") is not False:
        raise ReleaseError("evidence artifact expired or unavailable")
    # This archive holds one small JSON record. Never extract an Actions artifact on disk.
    limit = 64 * 1024
    if _positive(info.get("size_in_bytes")) > limit:
        raise ReleaseError("oversized evidence archive")
    payload = download(_positive(info.get("id")))
    if (
        len(payload) != info["size_in_bytes"]
        or info.get("digest") != f"sha256:{hashlib.sha256(payload).hexdigest()}"
    ):
        raise ReleaseError("Actions artifact digest mismatch")
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        if (
            archive.namelist() != [EVIDENCE_FILE]
            or archive.getinfo(EVIDENCE_FILE).file_size > limit
        ):
            raise ReleaseError(f"expected only {EVIDENCE_FILE} in the evidence archive")
        raw: object = json.loads(archive.read(EVIDENCE_FILE))
    if not isinstance(raw, dict):
        raise ReleaseError("expected a JSON evidence record")
    return cast("Json", raw)


def _verify_record(
    record: Json, product: Product, sha: str, run_id: int, attempt: int, mode: Mode
) -> None:
    expected: Json = {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "mode": mode,
        "product": product,
        "tag": "",
        "commit_sha": sha,
        "checkout_sha": sha,
        "run_id": run_id,
        "run_attempt": attempt,
    }
    for field, value in expected.items():
        if type(record.get(field)) is not type(value) or record.get(field) != value:
            raise ReleaseError(f"evidence does not match {field} {value!r}")
    version = record.get("version")
    if not isinstance(version, str) or not PACKAGE_VERSION.fullmatch(version):
        raise ReleaseError("missing or invalid artifact version")
    built = _positive(record.get("build_attempt"))
    if built > attempt:
        raise ReleaseError("invalid build attempt")
    if product == "python":
        digest = record.get("manifest_sha256")
        if not isinstance(digest, str) or not SHA256.fullmatch(digest):
            raise ReleaseError("missing or invalid manifest digest")
    elif record.get("signing_mode") != "ad-hoc" or built != attempt:
        raise ReleaseError("incorrect signing mode or attempt for the rehearsed image")

    remaining = _filenames(product, version)
    for item in _records(record.get("artifacts")):
        kind = item.get("kind")
        if (
            not isinstance(kind, str)
            or kind not in remaining
            or item.get("filename") != remaining.pop(kind)
        ):
            raise ReleaseError("unexpected rehearsal artifact name or kind")
        _positive(item.get("size_bytes"))
        digest = item.get("sha256")
        if not isinstance(digest, str) or not SHA256.fullmatch(digest):
            raise ReleaseError(f"invalid {kind} digest")
    if remaining:
        raise ReleaseError(f"missing artifacts: {', '.join(remaining)}")


def matching_evidence(
    product: Product,
    sha: str,
    ask: Callable[[str], Json],
    download: Callable[[int], bytes],
    *,
    mode: Mode = "rehearsal",
) -> str:
    """Find successful evidence for this input. The dispatch head may be another commit."""
    workflow = "macos-app.yml" if mode == "native-ci" else WORKFLOWS[product]
    name = f"{mode}-{product}-{sha}"
    data = ask(f"{REPOSITORY}/artifacts?name={name}&per_page=100")
    reason = f"no {mode} evidence for {sha}"
    for info in _records(data.get("artifacts")):
        if info.get("name") != name:
            continue
        try:
            owner = info.get("workflow_run")
            if not isinstance(owner, dict):
                raise ReleaseError("artifact has no workflow run")
            run_id = _positive(cast("Json", owner).get("id"))
            run = ask(f"{REPOSITORY}/runs/{run_id}")
            if (
                run.get("id") != run_id
                or run.get("path") != f".github/workflows/{workflow}"
                or run.get("event") != "workflow_dispatch"
                or run.get("head_branch") != "main"
                or run.get("status") != "completed"
                or run.get("conclusion") != "success"
            ):
                raise ReleaseError(f"run {run_id} is not a successful main dispatch of {workflow}")
            attempt = _positive(run.get("run_attempt"))
            _verify_record(_read_archive(info, download), product, sha, run_id, attempt, mode)
            return f"verified run {run_id} attempt {attempt} at {sha}"
        except (ReleaseError, RuntimeError, ValueError, zipfile.BadZipFile) as exc:
            reason = str(exc)
    raise ReleaseError(reason)


def main() -> None:
    parser = argparse.ArgumentParser(description="Record the checked macOS rehearsal image.")
    parser.add_argument("--commit-sha", required=True)
    parser.add_argument("--mode", choices=("rehearsal", "native-ci"), default="rehearsal")
    args = parser.parse_args()
    record = macos_evidence(
        ROOT,
        args.commit_sha,
        int(os.environ["GITHUB_RUN_ID"]),
        int(os.environ["GITHUB_RUN_ATTEMPT"]),
        mode=args.mode,
    )
    Path(EVIDENCE_FILE).write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
